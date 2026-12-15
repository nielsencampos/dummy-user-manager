"""
Alembic Environment

Runs the migrations online, on a SQLAlchemy engine over psycopg 3. The URL comes from
`config.attributes["database_url"]` (set by dummy_user_manager.db.migrate) or, for the
`alembic` command line, from DATABASE_URL. SQLAlchemy is used here only: the application's
queries stay raw SQL through psycopg.
"""

from __future__ import annotations

from alembic import context
from sqlalchemy import Engine, create_engine, pool
from sqlalchemy.engine import URL, make_url

from dummy_user_manager.core import load_database_url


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
    revision leaves the schema as it was.
    """
    url: str = context.config.attributes.get("database_url") or load_database_url()
    engine: Engine = create_engine(_engine_url(url), poolclass=pool.NullPool)

    try:
        with engine.connect() as connection:
            context.configure(connection=connection, transaction_per_migration=False)

            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline migrations (--sql) are not supported; run them against a database.")

run_migrations_online()
