"""
Database

The seam between the repositories and the connection pool: a connection is borrowed for one unit of
work (a statement, or a transaction) and given back right after it, so none is held while the
application does something slow, such as bcrypt or a call to another service.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from threading import local
from typing import Any

from psycopg import Connection


class Database:
    """
    Lends connections to the repositories, one unit of work at a time.

    Inside a unit of work, every repository built on the same Database uses the same connection, so
    a transaction opened by one covers the others. The current connection is kept per thread: one
    Database serves every request.
    """

    def __init__(self, borrow: Callable[[], AbstractContextManager[Connection[Any]]]) -> None:
        """
        Initialize Database with the source of its connections.

        Args:
            borrow (Callable[[], AbstractContextManager[Connection[Any]]]): Gives an autocommit
                connection for a `with` block and takes it back afterwards, such as a pool's
                `connection` method, or `get_connection`, which opens one and closes it.
        """
        self._borrow: Callable[[], AbstractContextManager[Connection[Any]]] = borrow
        self._current: local = local()

    @contextmanager
    def connection(self) -> Iterator[Connection[Any]]:
        """
        Borrow a connection for the block. A nested call gets the connection already borrowed.

        Yields:
            Connection[Any]: The connection, in autocommit.
        """
        current: Connection[Any] | None = getattr(self._current, "connection", None)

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
    def transaction(self) -> Iterator[Connection[Any]]:
        """
        Run the block in one transaction (a savepoint when one is already open): committed when
        the block ends, rolled back when it raises. Row locks taken inside last until then.

        Keep slow work out of the block: the connection and its locks are held throughout.

        Yields:
            Connection[Any]: The connection the transaction runs on.
        """
        with self.connection() as connection, connection.transaction():
            yield connection

    def ping(self) -> None:
        """
        Run a trivial query, to find out whether the database answers.

        Raises:
            psycopg.Error: If it does not.
        """
        with self.connection() as connection:
            connection.execute("SELECT 1")
