"""
Database Engine

What PostgreSQL and MySQL do differently, behind one interface. Everything the two share is written
once, in the repositories; what differs lives in one module per engine, next to this one.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from contextlib import AbstractContextManager
from typing import Any, Final, LiteralString, Protocol, Self

# Fixed sizes: a few concurrent requests per replica are plenty for this API, and replicas x
# POOL_MAX_SIZE stays below the default max_connections of both engines (100 and 151).
POOL_MIN_SIZE: Final[int] = 1
POOL_MAX_SIZE: Final[int] = 10
POOL_TIMEOUT_SECONDS: Final[float] = 30.0

# Give up a connection whose server vanished (a node lost, a network cut) after about 10 seconds.
# The system's defaults take minutes when a query was sent, and hours when one waits for its answer.
# A slow server is not affected: its system still acknowledges the probes. Readiness needs this: it
# runs one query at a time, which would otherwise stay on a dead connection with the database back.
KEEPALIVE_IDLE_SECONDS: Final[int] = 5
KEEPALIVE_INTERVAL_SECONDS: Final[int] = 2
KEEPALIVE_PROBES: Final[int] = 3
UNACKNOWLEDGED_TIMEOUT_MS: Final[int] = 10_000  # Linux only


class Connection(Protocol):
    """
    What the application uses of a connection, in autocommit, whatever its driver. A `with` block
    closes it at the end.
    """

    def __enter__(self) -> Self:
        """
        Enter the block.

        Returns:
            Self: The connection.
        """
        ...

    def __exit__(self, kind: Any, exception: Any, traceback: Any, /) -> Any:
        """
        Close the connection.

        Args:
            kind (Any): The type of what the block raised, if anything.
            exception (Any): What it raised.
            traceback (Any): Where.

        Returns:
            Any: Nothing the two drivers agree on.
        """
        ...

    def execute(self, query: Any, parameters: Any = ..., /) -> Any:
        """
        Run a statement and return its cursor, whose rows are tuples.

        Args:
            query (Any): The SQL, with `%s` placeholders.
            parameters (Any): The values for the placeholders.

        Returns:
            Any: The cursor.
        """
        ...

    def transaction(self) -> AbstractContextManager[Any]:
        """
        Run a block in a transaction, or in a savepoint when one is already open.

        Returns:
            AbstractContextManager[Any]: Commits when the block ends, rolls back when it raises.
        """
        ...

    def close(self) -> None:
        """
        Close the connection.
        """
        ...


class Cursor(Protocol):
    """
    What the application uses of a cursor whose rows are dicts keyed by column name.
    """

    @property
    def rowcount(self) -> int:
        """
        How many rows the last statement returned or matched, changed or not.

        Returns:
            int: The number of rows.
        """
        ...

    def execute(self, query: Any, parameters: Any = ..., /) -> Any:
        """
        Run a statement.

        Args:
            query (Any): The SQL, with `%s` placeholders.
            parameters (Any): The values for the placeholders.

        Returns:
            Any: Nothing the two drivers agree on.
        """
        ...

    def fetchone(self) -> Any:
        """
        Return the next row.

        Returns:
            Any: The row as a dict, or None when there are no more.
        """
        ...

    def fetchall(self) -> Any:
        """
        Return the remaining rows.

        Returns:
            Any: The rows, as dicts.
        """
        ...


class Pool(Protocol):
    """
    The application's connection pool.
    """

    @property
    def closed(self) -> bool:
        """
        Whether the pool was closed.

        Returns:
            bool: True after `close()`.
        """
        ...

    def connection(self) -> AbstractContextManager[Any]:
        """
        Lend a connection, checked first, for a `with` block.

        Returns:
            AbstractContextManager[Any]: Gives the connection and takes it back.
        """
        ...

    def close(self) -> None:
        """
        Close the pool and its connections.
        """
        ...


class Engine(ABC):
    """
    One of the databases the application runs on.

    Both give the same Python values: ids as text, times as aware UTC datetimes, booleans as bool.
    Both take ids as UUID and times as aware datetimes.

    Attributes:
        name (str): The engine's name, the same as in the DATABASE_URL scheme.
        title (str): The name as a person writes it.
        lock_row (LiteralString): What ends a SELECT that locks the rows it reads for an update that
            keeps their primary key.
        current_schema (LiteralString): The function that names the schema the tables are in.
        begin_snapshot (tuple[LiteralString, ...]): What opens a read-only transaction that sees the
            database as it was when it began, whatever others commit meanwhile.
        lock_copy (LiteralString): The query that waits for the lock of `migrate-db` on this
            database. The lock lasts at least until the transaction ends, and at most until the
            connection closes.
        refused_character (str | None): The one character that no text can have, if any.
    """

    name: str
    title: str
    lock_row: LiteralString
    current_schema: LiteralString
    begin_snapshot: tuple[LiteralString, ...]
    lock_copy: LiteralString
    refused_character: str | None

    @abstractmethod
    def connect(self, url: str, timeout: int | None = None) -> Connection:
        """
        Open one connection, in autocommit.

        Args:
            url (str): The database's URL.
            timeout (int | None): How many seconds to wait for the server; None for the default.

        Returns:
            Connection: The connection. Close it when done.
        """

    @abstractmethod
    def open_pool(self, url: str) -> Pool:
        """
        Open the application's pool and wait until its first connection works.

        Args:
            url (str): The database's URL.

        Returns:
            Pool: The open pool. Close it on shutdown.
        """

    @abstractmethod
    def cursor(self, connection: Any) -> AbstractContextManager[Cursor]:
        """
        Open a cursor whose rows are dicts.

        Args:
            connection (Any): A connection of this engine.

        Returns:
            AbstractContextManager[Cursor]: The cursor, closed at the end of the block.
        """

    @abstractmethod
    def contains(
        self, column: LiteralString, pattern: str, lowered: str
    ) -> tuple[LiteralString, list[str]]:
        """
        Build the condition "this column matches this LIKE pattern, in any case".

        Args:
            column (LiteralString): The column.
            pattern (str): The pattern, as typed.
            lowered (str): The same pattern in lowercase.

        Returns:
            tuple[LiteralString, list[str]]: The condition and its parameters.
        """

    @abstractmethod
    def violates(self, exception: BaseException, constraint: str) -> bool:
        """
        Tell whether an error is a duplicate that a unique index refused.

        Args:
            exception (BaseException): The error.
            constraint (str): The name of the index.

        Returns:
            bool: True when it is.
        """

    @abstractmethod
    def is_deadlock(self, exception: BaseException) -> bool:
        """
        Tell whether the server ended a transaction because of a deadlock. Nothing of it was
        written, so it can run again.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when it did.
        """

    @abstractmethod
    def is_lock_timeout(self, exception: BaseException) -> bool:
        """
        Tell whether a statement gave up waiting for a lock, for as long as its connection allows.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when it did.
        """

    @abstractmethod
    def is_missing_table(self, exception: BaseException) -> bool:
        """
        Tell whether an error means that the migrations have not run.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when a table does not exist.
        """
