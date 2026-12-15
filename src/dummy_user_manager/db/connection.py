"""
Database Connection

Opens connections to the database DATABASE_URL points to: the application's pool, and single
connections for the CLI scripts. The scheme of the URL chooses the engine (see the engines
package). The schema itself belongs to the Alembic migrations (see migrate.py).
"""

from __future__ import annotations

from time import monotonic, sleep
from typing import Final

from loguru import logger

from dummy_user_manager.core import load_database_url

from .database import Database
from .engines import UNAVAILABLE_ERRORS, Connection, Engine, Pool, engine_for
from .engines.base import POOL_MAX_SIZE, POOL_MIN_SIZE

WAIT_INTERVAL_SECONDS: Final[float] = 1.0
WAIT_CONNECT_TIMEOUT_SECONDS: Final[int] = 5


def open_pool(url: str | None = None) -> Pool:
    """
    Open the application's connection pool and wait until its first connection works.

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.

    Returns:
        Pool: The open pool. Close it on shutdown.

    Raises:
        ConfigurationError: If DATABASE_URL is missing or invalid.
        psycopg_pool.PoolTimeout: If no connection to PostgreSQL could be made in time.
        pymysql.err.OperationalError: The same, for MySQL.
    """
    target: str = url or load_database_url()
    engine: Engine = engine_for(target)
    pool: Pool = engine.open_pool(target)

    logger.info(
        "Database pool open — engine='{}', min_size={}, max_size={}.",
        engine.name,
        POOL_MIN_SIZE,
        POOL_MAX_SIZE,
    )

    return pool


def get_connection(url: str | None = None) -> Connection:
    """
    Open one connection, outside the pool.

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.

    Returns:
        Connection: An autocommit connection. Close it when done.

    Raises:
        ConfigurationError: If DATABASE_URL is missing or invalid.
        psycopg.OperationalError: If PostgreSQL cannot be reached.
        pymysql.err.OperationalError: If MySQL cannot be reached.
    """
    target: str = url or load_database_url()

    return engine_for(target).connect(target)


def script_database() -> Database:
    """
    Build the Database of a CLI script: it opens a connection for each unit of work and closes it.

    Returns:
        Database: The database DATABASE_URL points to. Nothing is opened yet.

    Raises:
        ConfigurationError: If DATABASE_URL is missing or invalid.
    """
    url: str = load_database_url()
    engine: Engine = engine_for(url)

    return Database(lambda: engine.connect(url), engine)


def wait_for_database(url: str | None = None, timeout: float = 60.0) -> None:
    """
    Wait until the database accepts connections, for a migration that may start before it does
    (the Kubernetes init container, a fresh compose stack).

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.
        timeout (float): How long to keep trying, in seconds.

    Raises:
        ConfigurationError: If DATABASE_URL is missing or invalid.
        psycopg.OperationalError: If PostgreSQL still refuses connections after the timeout.
        pymysql.err.OperationalError: The same, for MySQL.
    """
    target: str = url or load_database_url()
    engine: Engine = engine_for(target)
    deadline: float = monotonic() + timeout

    while True:
        try:
            engine.connect(target, WAIT_CONNECT_TIMEOUT_SECONDS).close()

            return
        except UNAVAILABLE_ERRORS:
            if monotonic() >= deadline:
                raise

            logger.info("Database not ready yet; retrying in {}s.", WAIT_INTERVAL_SECONDS)
            sleep(WAIT_INTERVAL_SECONDS)
