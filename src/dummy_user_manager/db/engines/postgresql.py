"""
PostgreSQL Engine

Connections through psycopg 3 and its pool.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from logging import LogRecord, getLogger
from os import getenv
from typing import Any, Final, LiteralString

from loguru import logger
from psycopg import Connection, connect
from psycopg.conninfo import conninfo_to_dict
from psycopg.errors import DeadlockDetected, LockNotAvailable, UndefinedTable, UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.string import TextLoader
from psycopg_pool import ConnectionPool

from dummy_user_manager.utils import describe_error

from .base import (
    KEEPALIVE_IDLE_SECONDS,
    KEEPALIVE_INTERVAL_SECONDS,
    KEEPALIVE_PROBES,
    POOL_MAX_SIZE,
    POOL_MIN_SIZE,
    POOL_TIMEOUT_SECONDS,
    UNACKNOWLEDGED_TIMEOUT_MS,
    Cursor,
    Engine,
)

# Every connection is in autocommit: each statement commits on its own, so a failed login still
# counts after the request ends with a 401. Code that needs several statements to be atomic opens a
# transaction explicitly.
#
# Two settings do not come from the server, whose defaults may be others. TimeZone=UTC makes the
# TIMESTAMPTZ columns come back in UTC. In READ COMMITTED, what is read after waiting for a lock is
# what is there now: a stricter level would end that transaction with an error.
SESSION_OPTIONS: Final[str] = r"-c TimeZone=UTC -c default_transaction_isolation=read\ committed"
CONNECTION_KWARGS: Final[dict[str, Any]] = {"autocommit": True, "options": SESSION_OPTIONS}

DEAD_PEER_KWARGS: Final[dict[str, int]] = {
    "keepalives_idle": KEEPALIVE_IDLE_SECONDS,
    "keepalives_interval": KEEPALIVE_INTERVAL_SECONDS,
    "keepalives_count": KEEPALIVE_PROBES,
    "tcp_user_timeout": UNACKNOWLEDGED_TIMEOUT_MS,
}


def _hide_server(record: LogRecord) -> bool:
    """
    Take the text of errors and the address of connections out of a line of the pool's own log,
    which goes to stderr each time that it cannot connect.

    Args:
        record (LogRecord): The line, changed in place.

    Returns:
        bool: Always True: the line is logged.
    """
    if isinstance(record.args, tuple):
        record.args = tuple(
            describe_error(value)
            if isinstance(value, BaseException)
            else value
            if isinstance(value, str | int | float)
            else type(value).__name__
            for value in record.args
        )

    return True


def _ids_as_text(connection: Connection[Any]) -> None:
    """
    Make a connection return UUID columns as text, the form the rest of the app uses.

    Args:
        connection (Connection[Any]): The connection.
    """
    connection.adapters.register_loader("uuid", TextLoader)


class PostgreSQL(Engine):
    """
    PostgreSQL.
    """

    name = "postgresql"
    title = "PostgreSQL"
    # Not FOR UPDATE: it would also hold back the insert of a token or an invite of that user.
    lock_row = "FOR NO KEY UPDATE"
    current_schema = "current_schema()"
    begin_snapshot = ("BEGIN ISOLATION LEVEL REPEATABLE READ, READ ONLY",)
    # Any constant; the migrations' lock is the number before it.
    lock_copy = "SELECT pg_advisory_xact_lock(4242002)"
    refused_character = "\0"

    def connect(self, url: str, timeout: int | None = None) -> Connection[Any]:
        """
        Open one connection, in autocommit.

        Args:
            url (str): The database's URL.
            timeout (int | None): How many seconds to wait for the server; None for libpq's default.

        Returns:
            Connection[Any]: The connection. Close it when done.

        Raises:
            psycopg.OperationalError: If the database cannot be reached.
        """
        connection: Connection[Any] = connect(url, connect_timeout=timeout, **CONNECTION_KWARGS)

        _ids_as_text(connection)

        return connection

    def open_pool(self, url: str) -> ConnectionPool:
        """
        Open the application's pool and wait until its first connection works.

        Args:
            url (str): The database's URL.

        Returns:
            ConnectionPool: The open pool. Close it on shutdown.

        Raises:
            psycopg_pool.PoolTimeout: If no connection could be made in time.
        """
        getLogger("psycopg.pool").addFilter(_hide_server)  # once, however many times it is called

        if conninfo_to_dict(url).get("options") or getenv("PGOPTIONS"):
            logger.warning(
                "The `options` of DATABASE_URL, or PGOPTIONS, are ignored: the API sets its own."
            )

        pool: ConnectionPool = ConnectionPool(
            url,
            min_size=POOL_MIN_SIZE,
            max_size=POOL_MAX_SIZE,
            timeout=POOL_TIMEOUT_SECONDS,
            kwargs={**CONNECTION_KWARGS, **DEAD_PEER_KWARGS},
            configure=_ids_as_text,
            check=ConnectionPool.check_connection,
            open=False,
            name="dummy-user-manager",
        )

        pool.open(wait=True, timeout=POOL_TIMEOUT_SECONDS)

        return pool

    def cursor(self, connection: Connection[Any]) -> AbstractContextManager[Cursor]:
        """
        Open a cursor whose rows are dicts.

        Args:
            connection (Connection[Any]): The connection.

        Returns:
            AbstractContextManager[Cursor]: The cursor, closed at the end of the block.
        """
        return connection.cursor(row_factory=dict_row)

    def contains(
        self, column: LiteralString, pattern: str, lowered: str
    ) -> tuple[LiteralString, list[str]]:
        """
        Build the condition "this column matches this LIKE pattern, in any case".

        ILIKE follows the locale of the database, which may know fewer letters than Python: hence
        the pattern in lowercase. As typed stays for a database whose locale is C, where ILIKE only
        matches an accented letter in the same case.

        Args:
            column (LiteralString): The column.
            pattern (str): The pattern, as typed.
            lowered (str): The same pattern in lowercase.

        Returns:
            tuple[LiteralString, list[str]]: The condition and its parameters.
        """
        return f"({column} ILIKE %s OR {column} ILIKE %s)", [pattern, lowered]

    def violates(self, exception: BaseException, constraint: str) -> bool:
        """
        Tell whether an error is a duplicate that a unique index refused.

        Args:
            exception (BaseException): The error.
            constraint (str): The name of the index.

        Returns:
            bool: True when it is.
        """
        return (
            isinstance(exception, UniqueViolation) and exception.diag.constraint_name == constraint
        )

    def is_deadlock(self, exception: BaseException) -> bool:
        """
        Tell whether the server ended a transaction because of a deadlock.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when it did.
        """
        return isinstance(exception, DeadlockDetected)

    def is_lock_timeout(self, exception: BaseException) -> bool:
        """
        Tell whether a statement gave up waiting for a lock.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when it did.
        """
        return isinstance(exception, LockNotAvailable)

    def is_missing_table(self, exception: BaseException) -> bool:
        """
        Tell whether an error means that the migrations have not run.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when a table does not exist.
        """
        return isinstance(exception, UndefinedTable)
