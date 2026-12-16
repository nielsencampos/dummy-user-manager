"""
Alembic Environment

Runs the migrations online, on a SQLAlchemy engine over the application's driver for the database.
The URL comes from `config.attributes["database_url"]` (set by dummy_user_manager.db.migrate) or,
for the `alembic` command line, from DATABASE_URL. SQLAlchemy runs SQL here only: the
application's queries stay raw SQL through the driver.
"""

from __future__ import annotations

from typing import Any, Final

from alembic import context
from sqlalchemy import Connection, create_engine, pool, text
from sqlalchemy import Engine as Alchemy
from sqlalchemy.engine import URL, make_url

from dummy_user_manager.core import load_database_url
from dummy_user_manager.db.engines import Engine, MySQL, engine_for
from dummy_user_manager.db.migrate import LOCK_WAIT_SECONDS

# Any constant shared by every migration run: each replica's init container migrates on start, and
# this lock makes them take turns, so the second one finds the schema already at head.
MIGRATION_LOCK_ID: Final[int] = 4_242_001
# MySQL's locks have names, at most 64 characters long and shared by the whole server, hence the
# database in it.
MYSQL_LOCK_NAME: Final[str] = (
    f"CONCAT('dum-migrate-{MIGRATION_LOCK_ID}-', LEFT(SHA2(DATABASE(), 256), 40))"
)


def _engine_url(url: str) -> URL:
    """
    Point a postgresql:// URL at the psycopg 3 driver, which SQLAlchemy does not pick by default.

    Args:
        url (str): The PostgreSQL URL.

    Returns:
        URL: The same URL with the `postgresql+psycopg` driver.
    """
    return make_url(url).set(drivername="postgresql+psycopg")


def _run_on_postgresql(connection: Connection) -> None:
    """
    Run the migrations in one transaction (PostgreSQL has transactional DDL), so a failing
    revision leaves the schema as it was, under an advisory lock held until it commits, so two
    runs at once never apply the same revision twice.

    Args:
        connection (Connection): The connection.
    """
    context.configure(connection=connection, transaction_per_migration=False)

    with context.begin_transaction():
        connection.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": MIGRATION_LOCK_ID})
        # After the advisory lock, which it would cut too. The default is to wait forever.
        connection.execute(text(f"SET LOCAL lock_timeout = '{LOCK_WAIT_SECONDS}s'"))
        context.run_migrations()


def _run_on_mysql(connection: Connection) -> None:
    """
    Run the migrations under a named lock, so that runs at once take turns. MySQL commits each DDL
    statement, so a failing revision keeps what it already did: running it again finishes it (see
    mysql_ddl.py). The connection is in autocommit, which stores the version of each revision
    right after it.

    Args:
        connection (Connection): The connection.

    Raises:
        RuntimeError: If the server does not give the lock.
    """
    # -1: wait for as long as it takes, as PostgreSQL does.
    if connection.scalar(text(f"SELECT GET_LOCK({MYSQL_LOCK_NAME}, -1)")) != 1:
        raise RuntimeError("Could not take the migrations' lock.")

    try:
        # The default is a year.
        connection.execute(text(f"SET SESSION lock_wait_timeout = {LOCK_WAIT_SECONDS}"))
        context.configure(connection=connection)

        with context.begin_transaction():
            context.run_migrations()
    finally:
        connection.execute(text(f"DO RELEASE_LOCK({MYSQL_LOCK_NAME})"))


def run_migrations_online() -> None:
    """
    Open a connection as the application does and run the migrations on it.
    """
    url: str = context.config.attributes.get("database_url") or load_database_url()
    engine: Engine = engine_for(url)
    is_mysql: bool = isinstance(engine, MySQL)
    creator: Any = lambda: engine.connect(url)  # noqa: E731 - Any: the drivers differ
    alchemy: Alchemy = (
        create_engine("mysql+pymysql://", creator=creator, poolclass=pool.NullPool)
        if is_mysql
        # Whatever the server's default: a run that waited for the lock must see what the other did.
        else create_engine(
            _engine_url(url), poolclass=pool.NullPool, isolation_level="READ COMMITTED"
        )
    )

    try:
        with alchemy.connect() as connection:
            if is_mysql:
                _run_on_mysql(connection)
            else:
                _run_on_postgresql(connection)
    finally:
        alchemy.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations (--sql) are not supported; run them against a database.")

run_migrations_online()
