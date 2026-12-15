"""
Database Connection

Opens PostgreSQL connections: the application's pool, and single connections for the CLI
scripts. The schema itself belongs to the Alembic migrations (see migrate.py).
"""

from __future__ import annotations

from time import monotonic, sleep
from typing import Any, Final

from loguru import logger
from psycopg import Connection, OperationalError, connect
from psycopg_pool import ConnectionPool

from dummy_user_manager.core import load_database_url

# Every connection is in autocommit: each statement commits on its own, so a failed login still
# counts after the request ends with a 401. Code that needs several statements to be atomic opens a
# transaction explicitly (`with connection.transaction():`). TimeZone=UTC makes the TIMESTAMPTZ
# columns come back in UTC whatever the server's default is.
CONNECTION_KWARGS: Final[dict[str, Any]] = {"autocommit": True, "options": "-c TimeZone=UTC"}

# Give up a connection whose server vanished (a node lost, a network cut) after about 10 seconds.
# The system's defaults take minutes when a query was sent, and hours when one waits for its answer.
# A slow server is not affected: its system still acknowledges the probes. Readiness needs this: it
# runs one query at a time, which would otherwise stay on a dead connection with the database back.
DEAD_PEER_KWARGS: Final[dict[str, int]] = {
    "keepalives_idle": 5,
    "keepalives_interval": 2,
    "keepalives_count": 3,
    "tcp_user_timeout": 10_000,  # milliseconds; Linux only, ignored elsewhere
}

# Fixed sizes: a few concurrent requests per replica are plenty for this API, and replicas x
# POOL_MAX_SIZE stays far below PostgreSQL's default max_connections (100).
POOL_MIN_SIZE: Final[int] = 1
POOL_MAX_SIZE: Final[int] = 10
POOL_OPEN_TIMEOUT_SECONDS: Final[float] = 30.0

WAIT_INTERVAL_SECONDS: Final[float] = 1.0


def open_pool(url: str | None = None) -> ConnectionPool:
    """
    Open the application's connection pool and wait until its first connection works.

    Args:
        url (str | None): The PostgreSQL URL; DATABASE_URL when None.

    Returns:
        ConnectionPool: The open pool. Close it on shutdown.

    Raises:
        ConfigurationError: If DATABASE_URL is missing or invalid.
        psycopg_pool.PoolTimeout: If no connection could be made in time.
    """
    pool: ConnectionPool = ConnectionPool(
        url or load_database_url(),
        min_size=POOL_MIN_SIZE,
        max_size=POOL_MAX_SIZE,
        kwargs={**CONNECTION_KWARGS, **DEAD_PEER_KWARGS},
        check=ConnectionPool.check_connection,
        open=False,
        name="dummy-user-manager",
    )

    pool.open(wait=True, timeout=POOL_OPEN_TIMEOUT_SECONDS)

    logger.info("Database pool open — min_size={}, max_size={}.", POOL_MIN_SIZE, POOL_MAX_SIZE)

    return pool


def get_connection(url: str | None = None) -> Connection[Any]:
    """
    Open one connection, outside the pool, for a CLI script.

    Args:
        url (str | None): The PostgreSQL URL; DATABASE_URL when None.

    Returns:
        Connection[Any]: An autocommit connection. Close it when done.

    Raises:
        ConfigurationError: If DATABASE_URL is missing or invalid.
        psycopg.OperationalError: If the database cannot be reached.
    """
    return connect(url or load_database_url(), **CONNECTION_KWARGS)


def wait_for_database(url: str | None = None, timeout: float = 60.0) -> None:
    """
    Wait until the database accepts connections, for a migration that may start before it does
    (the Kubernetes init container, a fresh compose stack).

    Args:
        url (str | None): The PostgreSQL URL; DATABASE_URL when None.
        timeout (float): How long to keep trying, in seconds.

    Raises:
        ConfigurationError: If DATABASE_URL is missing or invalid.
        psycopg.OperationalError: If the database still refuses connections after the timeout.
    """
    target: str = url or load_database_url()
    deadline: float = monotonic() + timeout

    while True:
        try:
            with connect(target, connect_timeout=5, **CONNECTION_KWARGS):
                return
        except OperationalError:
            if monotonic() >= deadline:
                raise

            logger.info("Database not ready yet; retrying in {}s.", WAIT_INTERVAL_SECONDS)
            sleep(WAIT_INTERVAL_SECONDS)
