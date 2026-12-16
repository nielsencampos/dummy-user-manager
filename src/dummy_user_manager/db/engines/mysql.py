"""
MySQL Engine

Connections through PyMySQL, with SQLAlchemy's QueuePool as the pool (PyMySQL has none). Nothing
else of SQLAlchemy is used here.

A connection sets everything the application counts on, instead of trusting the server's
configuration: the isolation level, the SQL mode, the time zone, the character set and how rows
are counted.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from datetime import UTC, datetime
from ssl import CERT_NONE, SSLContext, VerifyFlags, create_default_context
from time import monotonic, sleep
from typing import Any, Final, LiteralString
from uuid import UUID

from pymysql import connections, converters
from pymysql.constants import CLIENT, CR, ER, FIELD_TYPE
from pymysql.cursors import Cursor as TupleCursor
from pymysql.cursors import DictCursor
from pymysql.err import Error, IntegrityError, OperationalError, ProgrammingError
from sqlalchemy import event
from sqlalchemy.exc import DisconnectionError
from sqlalchemy.pool import QueuePool

from dummy_user_manager.core import (
    ConfigurationError,
    MySQLAddress,
    load_mysql_ca,
    parse_mysql_url,
)

from .base import (
    KEEPALIVE_IDLE_SECONDS,
    KEEPALIVE_INTERVAL_SECONDS,
    KEEPALIVE_PROBES,
    POOL_MAX_SIZE,
    POOL_TIMEOUT_SECONDS,
    UNACKNOWLEDGED_TIMEOUT_MS,
    Cursor,
    Engine,
)

CONNECT_TIMEOUT_SECONDS: Final[int] = 10
RETRY_INTERVAL_SECONDS: Final[float] = 1.0

# Strict, so a value that does not fit is an error and never a silent cut. No ANSI_QUOTES, no
# PIPES_AS_CONCAT and no NO_BACKSLASH_ESCAPES: each changes what a statement means.
SQL_MODE: Final[str] = (
    "ONLY_FULL_GROUP_BY,STRICT_ALL_TABLES,NO_ZERO_IN_DATE,NO_ZERO_DATE,"
    "ERROR_FOR_DIVISION_BY_ZERO,NO_ENGINE_SUBSTITUTION"
)
# MySQL's default is REPEATABLE READ, where a read after waiting for a lock may still return the
# row as it was before: the refresh rotation and the last admin check need the new one.
SESSION: Final[str] = (
    "SET SESSION transaction_isolation = 'READ-COMMITTED', SESSION time_zone = '+00:00'"
)


def _quote_time(value: datetime, mapping: Any = None) -> str:
    """
    Write an aware datetime as the UTC text of a DATETIME(6) column.

    Args:
        value (datetime): The time.
        mapping (Any): The driver's encoders, not used.

    Returns:
        str: The SQL literal.

    Raises:
        ValueError: If the time has no time zone: nothing says which one it is in.
    """
    if value.tzinfo is None:
        raise ValueError("A time without a time zone cannot be stored.")

    return f"'{value.astimezone(UTC).replace(tzinfo=None).isoformat(' ', 'microseconds')}'"


def _read_time(value: str) -> datetime:
    """
    Read a DATETIME(6) column, which is always in UTC.

    Args:
        value (str): The column's text.

    Returns:
        datetime: The aware time.
    """
    return datetime.fromisoformat(value).replace(tzinfo=UTC)


def _read_string(value: str | bytes) -> str:
    """
    Read a CHAR or BINARY column. The only binary columns of the schema are the ids, BINARY(16).

    Args:
        value (str | bytes): The column's text, or the bytes of an id.

    Returns:
        str: The text, or the id as text.
    """
    return str(UUID(bytes=value)) if isinstance(value, bytes) else value


# Types to the functions that write them, and column types to the functions that read them.
CONVERSIONS: Final[dict[Any, Any]] = {
    **converters.conversions,
    datetime: _quote_time,
    UUID: lambda value, mapping=None: f"x'{value.hex}'",
    FIELD_TYPE.DATETIME: _read_time,
    FIELD_TYPE.STRING: _read_string,
    FIELD_TYPE.TINY: lambda value: value != "0",  # BOOLEAN is a TINYINT, the only one here
}


class ListCursor(TupleCursor):
    """
    PyMySQL's cursor, whose `fetchall()` returns a list, as psycopg's does.
    """

    def fetchall(self) -> Any:
        """
        Return the remaining rows.

        Returns:
            Any: The rows, as a list of tuples.
        """
        return list(super().fetchall())


class MySQLConnection(connections.Connection):
    """
    A PyMySQL connection with psycopg's `execute()` and `transaction()`.
    """

    _depth: int = 0
    _read_timeout: float | None  # PyMySQL's, which has no public way to change it

    def wait_for_slow_queries(self) -> None:
        """
        Drop the read timeout, which was for the login. From here on a slow query is not an error:
        the socket's options find out when the server is gone.
        """
        self._read_timeout = None

    def execute(self, query: str, parameters: Any = None, /) -> ListCursor:
        """
        Run a statement and return its cursor, whose rows are tuples.

        Args:
            query (str): The SQL, with `%s` placeholders.
            parameters (Any): The values for the placeholders.

        Returns:
            ListCursor: The cursor.
        """
        cursor: Any = self.cursor(ListCursor)

        cursor.execute(query, parameters)

        return cursor

    @contextmanager
    def transaction(self, force_rollback: bool = False) -> Iterator[None]:
        """
        Run the block in a transaction, or in a savepoint when one is already open.

        Args:
            force_rollback (bool): Undo the block even when it does not raise.

        Yields:
            None: Control, inside the transaction.
        """
        savepoint: str | None = f"dum_{self._depth}" if self._depth else None

        if savepoint is None:
            self.begin()
        else:
            self.query(f"SAVEPOINT {savepoint}")

        self._depth += 1

        try:
            yield
        except BaseException:
            # A deadlock or a lost connection already ended the transaction and its savepoints, so
            # this may fail too. The first error is the one that says what happened.
            with suppress(Error):
                self._undo(savepoint)

            raise
        else:
            if force_rollback:
                self._undo(savepoint)
            elif savepoint is None:
                self.commit()
            else:
                self.query(f"RELEASE SAVEPOINT {savepoint}")
        finally:
            self._depth -= 1

    def _undo(self, savepoint: str | None) -> None:
        """
        Roll back to a savepoint, or the whole transaction.

        Args:
            savepoint (str | None): The savepoint; None for the transaction.
        """
        if savepoint is None:
            self.rollback()
        else:
            self.query(f"ROLLBACK TO SAVEPOINT {savepoint}")


def _tls(ca: str | None) -> SSLContext:
    """
    Build the TLS settings of a connection. Giving them to PyMySQL makes TLS required.

    Args:
        ca (str | None): The file with the CA's certificate; None to trust any server.

    Returns:
        SSLContext: The settings.
    """
    context: SSLContext = create_default_context(cafile=ca)
    # Private CAs often leave out the extensions that the strict mode asks for, as MySQL's own do.
    context.verify_flags &= ~VerifyFlags.VERIFY_X509_STRICT

    if ca is None:
        context.check_hostname = False
        context.verify_mode = CERT_NONE

    return context


def _open_socket(address: MySQLAddress, timeout: int) -> socket.socket:
    """
    Connect to the server with the options that give up a dead connection: PyMySQL has no setting
    for them, and its read timeout would also end a query that is only slow.

    Args:
        address (MySQLAddress): The server.
        timeout (int): How many seconds to wait for it.

    Returns:
        socket.socket: The connected socket.

    Raises:
        OperationalError: If the server cannot be reached.
    """
    try:
        sock: socket.socket = socket.create_connection((address.host, address.port), timeout)
    except OSError as exception:
        raise OperationalError(2003, f"Can't connect to the MySQL server ({exception})") from None

    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)

    # Not every system has all of them (macOS lacks the first and the last).
    for option, value in (
        ("TCP_KEEPIDLE", KEEPALIVE_IDLE_SECONDS),
        ("TCP_KEEPINTVL", KEEPALIVE_INTERVAL_SECONDS),
        ("TCP_KEEPCNT", KEEPALIVE_PROBES),
        ("TCP_USER_TIMEOUT", UNACKNOWLEDGED_TIMEOUT_MS),
    ):
        if hasattr(socket, option):
            sock.setsockopt(socket.IPPROTO_TCP, getattr(socket, option), value)

    return sock


class MySQLPool:
    """
    SQLAlchemy's QueuePool, with the interface of psycopg's pool.
    """

    def __init__(self, engine: MySQL, url: str) -> None:
        """
        Create the pool, with no connection yet.

        Args:
            engine (MySQL): Opens the connections.
            url (str): The database's URL.
        """
        self.closed: bool = False
        creator: Any = lambda: engine.connect(url)  # noqa: E731 - Any: PyMySQL has no types
        self._pool: QueuePool = QueuePool(
            creator,
            pool_size=POOL_MAX_SIZE,
            max_overflow=0,
            timeout=POOL_TIMEOUT_SECONDS,
        )

        event.listen(self._pool, "checkout", self._check)

    @staticmethod
    def _check(connection: MySQLConnection, record: Any, proxy: Any) -> None:
        """
        Check a connection before it is lent: the pool replaces one that no longer works.

        Args:
            connection (MySQLConnection): The connection.
            record (Any): The pool's record of it, not used.
            proxy (Any): The pool's wrapper, not used.

        Raises:
            DisconnectionError: If the connection is dead.
        """
        try:
            connection.ping()
        except (Error, OSError) as exception:
            raise DisconnectionError() from exception

    @contextmanager
    def connection(self) -> Iterator[MySQLConnection]:
        """
        Lend a connection for a `with` block.

        Yields:
            MySQLConnection: The connection.
        """
        lent: Any = self._pool.connect()

        try:
            yield lent.dbapi_connection
        finally:
            lent.close()

    def open(self, timeout: float) -> None:
        """
        Wait until the first connection works.

        Args:
            timeout (float): How long to keep trying, in seconds.

        Raises:
            OperationalError: If the database still refuses connections after the timeout.
        """
        deadline: float = monotonic() + timeout

        while True:
            try:
                with self.connection():
                    return
            except OperationalError:
                if monotonic() >= deadline:
                    raise

                sleep(RETRY_INTERVAL_SECONDS)

    def close(self) -> None:
        """
        Close the pool and its connections.
        """
        self.closed = True
        self._pool.dispose()


class MySQL(Engine):
    """
    MySQL.
    """

    name = "mysql"
    title = "MySQL"
    # Stronger than PostgreSQL's: it also holds back the insert of a token or an invite of that
    # user. Nothing inserts one without this lock.
    lock_row = "FOR UPDATE"
    current_schema = "DATABASE()"
    begin_snapshot = (
        "SET TRANSACTION ISOLATION LEVEL REPEATABLE READ",
        "START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY",
    )
    # The names are shared by the whole server, hence the database in it (see migrations/env.py).
    # Held until the connection closes; -1 waits for as long as it takes.
    lock_copy = "SELECT GET_LOCK(CONCAT('dum-copy-', LEFT(SHA2(DATABASE(), 256), 40)), -1)"
    refused_character = None

    def connect(self, url: str, timeout: int | None = None) -> MySQLConnection:
        """
        Open one connection, in autocommit.

        Always with TLS. With MYSQL_SSL_CA, the server's certificate and name are checked; without
        it, whoever answers is trusted.

        A server without TLS is refused every time. PyMySQL could log in to one only while the
        server remembers the user, so the API would stop working after the server's next restart.

        Args:
            url (str): The database's URL.
            timeout (int | None): How many seconds to wait for the server; None for 10.

        Returns:
            MySQLConnection: The connection. Close it when done.

        Raises:
            ConfigurationError: If the URL or MYSQL_SSL_CA is wrong, or the server has no TLS.
            OperationalError: If the database cannot be reached.
        """
        address: MySQLAddress = parse_mysql_url(url)
        seconds: int = timeout or CONNECT_TIMEOUT_SECONDS
        connection: MySQLConnection = MySQLConnection(
            host=address.host,
            port=address.port,
            user=address.user,
            password=address.password,
            database=address.database,
            charset="utf8mb4",
            collation="utf8mb4_0900_bin",
            autocommit=True,
            sql_mode=SQL_MODE,
            init_command=SESSION,
            client_flag=CLIENT.FOUND_ROWS,  # count the rows an UPDATE matched, as PostgreSQL does
            conv=CONVERSIONS,
            ssl=_tls(load_mysql_ca()),
            read_timeout=seconds,
            defer_connect=True,
        )

        try:
            connection.connect(_open_socket(address, seconds))
        except OperationalError as exception:
            if exception.args[0] == CR.CR_SSL_CONNECTION_ERROR:
                raise ConfigurationError(
                    "The MySQL server does not offer TLS, which the API needs: enable it on the "
                    "server."
                ) from exception

            raise

        connection.wait_for_slow_queries()

        return connection

    def open_pool(self, url: str) -> MySQLPool:
        """
        Open the application's pool and wait until its first connection works.

        Args:
            url (str): The database's URL.

        Returns:
            MySQLPool: The open pool. Close it on shutdown.

        Raises:
            OperationalError: If no connection could be made in time.
        """
        pool: MySQLPool = MySQLPool(self, url)

        pool.open(POOL_TIMEOUT_SECONDS)

        return pool

    def cursor(self, connection: MySQLConnection) -> AbstractContextManager[Cursor]:
        """
        Open a cursor whose rows are dicts.

        Args:
            connection (MySQLConnection): The connection.

        Returns:
            AbstractContextManager[Cursor]: The cursor, closed at the end of the block.
        """
        return connection.cursor(DictCursor)

    def contains(
        self, column: LiteralString, pattern: str, lowered: str
    ) -> tuple[LiteralString, list[str]]:
        """
        Build the condition "this column matches this LIKE pattern, in any case".

        The pattern must not go through LOWER(): MySQL's leaves some capitals as they are and turns
        others into nothing. It is right for every letter a name or an email may be stored with.

        Args:
            column (LiteralString): The column.
            pattern (str): The pattern, as typed; not used.
            lowered (str): The same pattern in lowercase.

        Returns:
            tuple[LiteralString, list[str]]: The condition and its parameters.
        """
        return f"LOWER({column}) LIKE %s", [lowered]

    def violates(self, exception: BaseException, constraint: str) -> bool:
        """
        Tell whether an error is a duplicate that a unique index refused.

        Args:
            exception (BaseException): The error.
            constraint (str): The name of the index.

        Returns:
            bool: True when it is.
        """
        # The message ends in `for key 'users.users_email_key'`, after the duplicated value.
        return (
            isinstance(exception, IntegrityError)
            and exception.args[0] == ER.DUP_ENTRY
            and str(exception.args[1]).endswith(f".{constraint}'")
        )

    def is_deadlock(self, exception: BaseException) -> bool:
        """
        Tell whether the server ended a transaction because of a deadlock.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when it did.
        """
        return isinstance(exception, OperationalError) and exception.args[0] == ER.LOCK_DEADLOCK

    def is_lock_timeout(self, exception: BaseException) -> bool:
        """
        Tell whether a statement gave up waiting for a lock.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when it did.
        """
        return isinstance(exception, OperationalError) and exception.args[0] == ER.LOCK_WAIT_TIMEOUT

    def is_missing_table(self, exception: BaseException) -> bool:
        """
        Tell whether an error means that the migrations have not run.

        Args:
            exception (BaseException): The error.

        Returns:
            bool: True when a table does not exist.
        """
        return isinstance(exception, ProgrammingError) and exception.args[0] == ER.NO_SUCH_TABLE
