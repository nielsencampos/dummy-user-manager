"""
Alembic Environment

Runs the migrations online, on a SQLAlchemy engine over psycopg 3. The URL comes from
`config.attributes["database_url"]` (set by dummy_user_manager.db.migrate) or, for the
`alembic` command line, from DATABASE_URL. SQLAlchemy is used here only: the application's
queries stay raw SQL through psycopg.
"""

from __future__ import annotations

from typing import Final

from alembic import context
from sqlalchemy import Engine, create_engine, pool, text
from sqlalchemy.engine import URL, make_url

from dummy_user_manager.core import load_database_url

# Any constant shared by every migration run: each replica's init container migrates on start, and
# this lock makes them take turns, so the second one finds the schema already at head.
MIGRATION_LOCK_ID: Final[int] = 4_242_001


def _engine_url(url: str) -> URL:
    """
    Point a postgresql:// URL at the psycopg 3 driver, which SQLAlchemy does not pick by default.

    Args:
        url (str): The PostgreSQL URL.

    Returns:
        URL: The same URL with the `postgresql+psycopg` driver.
    """
    return make_url(url).set(drivername="postgresql+psycopg")


def run_migrations_online() -> None:
    """
    Run the migrations in one transaction (PostgreSQL has transactional DDL), so a failing
    revision leaves the schema as it was, under an advisory lock held until it commits, so two
    runs at once never apply the same revision twice.
    """
    url: str = context.config.attributes.get("database_url") or load_database_url()
    engine: Engine = create_engine(_engine_url(url), poolclass=pool.NullPool)

    try:
        with engine.connect() as connection:
            context.configure(connection=connection, transaction_per_migration=False)

            with context.begin_transaction():
                connection.execute(
                    text("SELECT pg_advisory_xact_lock(:id)"), {"id": MIGRATION_LOCK_ID}
                )
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations (--sql) are not supported; run them against a database.")

run_migrations_online()
