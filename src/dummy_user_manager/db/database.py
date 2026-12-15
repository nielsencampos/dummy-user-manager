"""
Database

The seam between the repositories and the connection pool: a connection is borrowed for one unit of
work (a statement, or a transaction) and given back right after it, so none is held while the
application does something slow, such as bcrypt or a call to another service.

It is also the seam between the repositories and the driver: they run SQL through it and get dicts
back, the same ones from every engine.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import AbstractContextManager, contextmanager
from threading import local
from typing import Any, Final, LiteralString

from loguru import logger

from .engines import Connection, Cursor, Engine

MAX_ATTEMPTS: Final[int] = 3


class Database:
    """
    Lends connections to the repositories, one unit of work at a time.

    Inside a unit of work, every repository built on the same Database uses the same connection, so
    a transaction opened by one covers the others. The current connection is kept per thread: one
    Database serves every request.
    """

    def __init__(self, borrow: Callable[[], AbstractContextManager[Any]], engine: Engine) -> None:
        """
        Initialize Database with the source of its connections.

        Args:
            borrow (Callable[[], AbstractContextManager[Any]]): Gives an autocommit connection for a
                `with` block and takes it back afterwards, such as a pool's `connection` method, or
                an engine's `connect`, whose connection the block closes.
            engine (Engine): The engine of those connections.
        """
        self.engine: Engine = engine
        self._borrow: Callable[[], Any] = borrow
        self._current: local = local()

    @contextmanager
    def connection(self) -> Iterator[Connection]:
        """
        Borrow a connection for the block. A nested call gets the connection already borrowed.

        Yields:
            Connection: The connection, in autocommit.
        """
        current: Connection | None = getattr(self._current, "connection", None)

        if current is not None:
            yield current

            return

        with self._borrow() as connection:
            self._current.connection = connection

            try:
                yield connection
            finally:
                self._current.connection = None

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """
        Run the block in one transaction (a savepoint when one is already open): committed when
        the block ends, rolled back when it raises. Row locks taken inside last until then.

        Keep slow work out of the block: the connection and its locks are held throughout. Use
        `run()` unless the block is already inside one: it also survives a deadlock.

        Yields:
            None: Control, inside the transaction.
        """
        depth: int = getattr(self._current, "depth", 0)

        with self.connection() as connection, connection.transaction():
            self._current.depth = depth + 1

            try:
                yield
            finally:
                self._current.depth = depth

    def run[Result](self, work: Callable[[], Result]) -> Result:
        """
        Run a whole unit of work in one transaction, again from the start if the database ends it
        because of a deadlock: nothing of it was written then.

        The work may run up to MAX_ATTEMPTS times, so it must do nothing outside the database and
        read again whatever it decides on. Inside another transaction it runs once, in a savepoint:
        a deadlock ends that whole transaction, so only the outermost `run()` can start again.

        Args:
            work (Callable[[], Result]): The unit of work.

        Returns:
            Result: What the work returned.
        """
        attempts: int = 1 if getattr(self._current, "depth", 0) else MAX_ATTEMPTS

        for attempt in range(1, attempts):
            try:
                with self.transaction():
                    return work()
            except Exception as exception:
                if not self.engine.is_deadlock(exception):
                    raise

                logger.debug("Deadlock; running the transaction again — attempt={}.", attempt + 1)

        with self.transaction():
            return work()

    @contextmanager
    def snapshot(self) -> Iterator[None]:
        """
        Run the block in a read-only transaction that sees the database as it is now: the server
        refuses any write, and nothing that others commit meanwhile shows up.

        Yields:
            None: Control, inside the transaction.
        """
        with self.connection() as connection:
            for statement in self.engine.begin_snapshot:
                connection.execute(statement)

            try:
                yield
            finally:
                connection.execute("ROLLBACK")

    @contextmanager
    def _cursor(self) -> Iterator[Cursor]:
        """
        Borrow a connection for the block, with a cursor whose rows are dicts.

        Yields:
            Cursor: The cursor.
        """
        with self.connection() as connection, self.engine.cursor(connection) as cursor:
            yield cursor

    def fetch_one(
        self, query: LiteralString, parameters: Sequence[Any] = ()
    ) -> dict[str, Any] | None:
        """
        Run a query and return its first row.

        Args:
            query (LiteralString): The SQL, with `%s` placeholders.
            parameters (Sequence[Any]): The values for the placeholders.

        Returns:
            dict[str, Any] | None: The row, or None when no row matched.
        """
        with self._cursor() as cursor:
            cursor.execute(query, parameters)

            return cursor.fetchone()

    def fetch_all(
        self, query: LiteralString, parameters: Sequence[Any] = ()
    ) -> list[dict[str, Any]]:
        """
        Run a query and return its rows.

        Args:
            query (LiteralString): The SQL, with `%s` placeholders.
            parameters (Sequence[Any]): The values for the placeholders.

        Returns:
            list[dict[str, Any]]: The rows.
        """
        with self._cursor() as cursor:
            cursor.execute(query, parameters)

            return list(cursor.fetchall())

    def execute(self, query: LiteralString, parameters: Sequence[Any] = ()) -> int:
        """
        Run a write.

        Args:
            query (LiteralString): The SQL, with `%s` placeholders.
            parameters (Sequence[Any]): The values for the placeholders.

        Returns:
            int: How many rows it matched, the ones that already had the new values included.
        """
        with self._cursor() as cursor:
            cursor.execute(query, parameters)

            return cursor.rowcount

    def ping(self) -> None:
        """
        Run a trivial query, to find out whether the database answers.

        Raises:
            psycopg.Error: If PostgreSQL does not.
            pymysql.Error: If MySQL does not.
        """
        self.fetch_one("SELECT 1 AS answer")
