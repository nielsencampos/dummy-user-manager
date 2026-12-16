"""
Engine Tests

What must hold on PostgreSQL and on MySQL alike, where the two need different code for it: filters
in any case, the largest values, deadlocks, dead and slow servers. Then what is only MySQL's: its
URL, its session, TLS and migrations that stop halfway.
"""

from __future__ import annotations

import socket
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier, Event
from time import monotonic
from typing import Any, Final
from uuid import UUID

from alembic import command
from cryptography import x509
from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256R1,
    EllipticCurvePrivateKey,
    generate_private_key,
)
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient
from httpx2 import Response
from loguru import logger
from psycopg.errors import DeadlockDetected
from psycopg_pool import PoolTimeout
from pymysql import connect
from pymysql.err import DataError, Error, OperationalError
from pytest import MonkeyPatch, TempPathFactory, fixture, mark, raises
from sqlalchemy.exc import OperationalError as AlchemyOperationalError
from testcontainers.community.mysql import MySqlContainer

from dummy_user_manager._scripts import migrate
from dummy_user_manager.core import (
    ConfigurationError,
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    MySQLAddress,
    load_database_url,
    parse_mysql_url,
)
from dummy_user_manager.db import (
    UNAVAILABLE_ERRORS,
    Connection,
    Database,
    Pool,
    alembic_config,
    downgrade,
    engine_for,
    mysql_ddl,
    open_pool,
    upgrade,
)
from dummy_user_manager.db.engines import mysql, postgresql
from dummy_user_manager.db.engines.mysql import MySQLConnection
from dummy_user_manager.repositories import UserRepository
from dummy_user_manager.schemas import TokenResponse, UserCreate, UserResponse
from dummy_user_manager.services import AuthService, UserService, user_service
from dummy_user_manager.services.token_service import hash_token

from .conftest import (
    ADMIN_PASSWORD,
    MYSQL_IMAGE,
    USER_PASSWORD,
    database_on,
    limit_lock_wait,
    open_connection,
    same,
)
from .test_concurrency import Attempt
from .test_migrations import TABLES, columns, tables

# A capital letter and the one it becomes. MySQL's LOWER() leaves the second as it is and turns the
# third into nothing; PostgreSQL's does not know the fourth. The last two need care in Python.
CAPITALS: Final[list[tuple[str, str]]] = [
    ("Á", "á"),
    ("Ა", "ა"),
    ("Ⱥ", "ⱥ"),
    ("Ⱟ", "ⱟ"),
    ("Σ", "σ"),
    ("İ", "i"),
]


class TestFilters:
    """
    Tests for the filters of the list, which find the same users on both databases.
    """

    @mark.parametrize(("capital", "small"), CAPITALS)
    def test_any_case(self, repository: UserRepository, capital: str, small: str) -> None:
        """
        A capital letter finds the small one, wherever it is in the word.
        """
        repository.create("Ana Lima", f"x{small}y@example.com", "hash")
        repository.create("Bia Lima", "xy@example.com", "hash")

        for text in (capital, small, f"X{capital}", f"{capital}Y"):
            users, total = repository.get_all(email=text)

            assert total == 1, text
            assert users[0]["name"] == "Ana Lima"

    def test_accents_are_letters(self, repository: UserRepository) -> None:
        """
        A letter with an accent is not the one without it, in a name and in a unique email.
        """
        repository.create("José Lima", "josé@example.com", "hash")
        repository.create("Jose Lima", "jose@example.com", "hash")

        assert repository.get_all(name="JOSÉ")[1] == 1
        assert repository.get_all(name="jose")[1] == 1
        assert repository.get_by_email("JOSÉ@example.com")["name"] == "José Lima"

        with raises(EmailAlreadyExistsError):
            repository.create("Ana Lima", "JOSÉ@example.com", "hash")

    def test_special_characters_are_themselves(self, repository: UserRepository) -> None:
        """
        `%`, `_`, `\\` and a quote match only themselves.
        """
        for index, text in enumerate(["a%b", "a_b", r"a\b", "a'b", r"a\%b"]):
            repository.create("Ana Lima", f"{text}@{index}.com", "hash")

        found: dict[str, int] = {
            text: repository.get_all(email=text)[1]
            for text in ("%", "_", "\\", "'", r"\%", "a%b", "a_b", "a'b")
        }

        assert found == {
            "%": 2,
            "_": 1,
            "\\": 2,
            "'": 1,
            r"\%": 1,
            "a%b": 1,
            "a_b": 1,
            "a'b": 1,
        }


class TestSizes:
    """
    Tests for the largest values the schemas accept, which every column must hold whole.
    """

    def test_name(self, service: UserService) -> None:
        """
        The longest name, in letters of two bytes.
        """
        name: str = f"{'é' * 127} {'É' * 127}"

        created: UserResponse = service.create_user(UserCreate(name=name, email="a@example.com"))

        assert len(name) == 255
        assert service.get_user(created.id).name == name

    def test_email(self, service: UserService) -> None:
        """
        The longest email, whose letters take two characters each in lowercase.
        """
        payload: UserCreate = UserCreate(
            name="Ana Lima", email=f"{'İ' * 32}@{'a' * 60}.{'b' * 60}.{'c' * 50}.com"
        )

        assert service.get_user(service.create_user(payload).id).email == payload.email
        assert payload.email.startswith("i̇" * 32)

    @mark.only_on("mysql")
    def test_too_long_is_refused_and_not_cut(self, repository: UserRepository) -> None:
        """
        A value that does not fit, which no schema lets through, is an error and not a shorter one.
        """
        with raises(DataError):
            repository.create("a" * 256, "a@example.com", "hash")

        assert repository.get_all()[1] == 0


def deadlock(engine: str) -> Exception:
    """
    Build the error a deadlock raises.

    Args:
        engine (str): The database.

    Returns:
        Exception: The driver's error.
    """
    return OperationalError(1213, "Deadlock") if engine == "mysql" else DeadlockDetected("Deadlock")


class Rival:
    """
    A transaction that locks two users in the opposite order of ours, and that the database keeps
    when it ends one of the two.
    """

    def __init__(self, connection: Connection) -> None:
        """
        Prepare the transaction.

        Args:
            connection (Connection): A connection of its own.
        """
        self._database: Database = database_on(connection)
        self._users: UserRepository = UserRepository(self._database)
        self._holds: Event = Event()
        self._attempt: Attempt | None = None

        limit_lock_wait(connection)

        # PostgreSQL ends whoever finds the deadlock, after waiting this long. MySQL ends whoever
        # wrote fewer rows, so this one writes many.
        if not isinstance(connection, MySQLConnection):
            connection.execute("SET deadlock_timeout = '8s'")

    def hold(self, first: str, then: str) -> None:
        """
        Lock a user, and wait for another that our transaction holds.

        Args:
            first (str): The user to lock.
            then (str): The user to wait for.
        """

        def work() -> None:
            """
            Lock both, and undo everything at the end.
            """
            with suppress(InterruptedError), self._database.transaction():
                self._users.lock(first)

                for index in range(50):
                    self._users.create("Ana Lima", f"rival{index}@example.com", "hash")

                self._holds.set()
                self._users.lock(then)

                raise InterruptedError

        self._attempt = Attempt(work)

        assert self._holds.wait(5)
        assert self._attempt.is_waiting()

    def finish(self) -> str:
        """
        Wait for the transaction to end.

        Returns:
            str: "ok", or the name of the error it got.
        """
        assert self._attempt is not None

        return self._attempt.finish()


class TestDeadlocks:
    """
    Tests for a transaction that the database ends because of a deadlock.
    """

    @mark.parametrize("is_nested", [False, True])
    def test_both_sides_finish(
        self,
        database_url: str,
        repository: UserRepository,
        admin: UserResponse,
        user: UserResponse,
        is_nested: bool,
    ) -> None:
        """
        Two transactions that lock the same rows in opposite orders both write in the end: the one
        the database ended runs again, from its first statement. The same when the deadlock is in a
        nested unit of work.
        """
        both_hold_one: Barrier = Barrier(2)
        attempts: list[str] = []

        def rename(database: Database, first: str, second: str) -> None:
            """
            Lock two users, one after the other, and write both.

            Args:
                database (Database): The database.
                first (str): The user to lock first.
                second (str): The other one.
            """
            users: UserRepository = UserRepository(database)

            def work() -> None:
                """
                Lock and write, with the other side holding its first lock on the first attempt.
                """
                attempts.append(first)
                users.increment_failed_attempts(first)

                if len(attempts) <= 2:
                    both_hold_one.wait(5)

                users.increment_failed_attempts(second)

            def outer() -> None:
                """
                Run the work inside another unit of work.
                """
                database.run(work)

            database.run(outer if is_nested else work)

        with open_connection(database_url) as one, open_connection(database_url) as two:
            for connection in (one, two):
                limit_lock_wait(connection)

            sides: list[Attempt] = [
                Attempt(lambda: rename(database_on(one), admin.id, user.id)),
                Attempt(lambda: rename(database_on(two), user.id, admin.id)),
            ]

            assert [side.finish() for side in sides] == ["ok", "ok"]

        assert len(attempts) == 3
        assert [
            repository.get_by_id(each.id)["failed_login_attempts"] for each in (admin, user)
        ] == [2, 2]

    @fixture()
    def rival(self, database_url: str, db: Connection) -> Iterator[Rival]:
        """
        Another transaction, to have a deadlock with.

        Args:
            database_url (str): The session's database URL.
            db (Connection): The test database connection fixture, so this one closes first.

        Yields:
            Rival: The transaction, not started.
        """
        with open_connection(database_url) as connection:
            yield Rival(connection)

    @fixture()
    def log(self) -> Iterator[list[str]]:
        """
        What is logged at INFO and above.

        Yields:
            list[str]: The messages.
        """
        messages: list[str] = []
        sink: int = logger.add(messages.append, format="{message}", level="INFO")

        yield messages

        logger.remove(sink)

    def test_login_leaves_one_session(
        self,
        auth_service: AuthService,
        admin: UserResponse,
        user: UserResponse,
        rival: Rival,
        db: Connection,
        log: list[str],
    ) -> None:
        """
        A login that the database ends after its session was stored runs again and leaves one
        refresh token, the one it returns, and one line in the log.
        """
        sessions: list[TokenResponse] = []
        users: UserRepository = auth_service.users.repository

        def start_session(current: UserResponse) -> TokenResponse:
            """
            Store the session and then, the first time, ask for the row the rival holds.

            Args:
                current (UserResponse): The user who logged in.

            Returns:
                TokenResponse: The session.
            """
            sessions.append(auth_service.tokens.start_session(current))

            if len(sessions) == 1:
                rival.hold(admin.id, then=user.id)
                users.lock(admin.id)

            return sessions[-1]

        returned: TokenResponse = auth_service.users.login(user.email, USER_PASSWORD, start_session)

        assert rival.finish() == "ok"
        assert len(sessions) == 2
        assert returned is sessions[1]
        assert db.execute("SELECT token_hash FROM refresh_tokens").fetchall() == [
            (hash_token(returned.refresh_token),)
        ]
        assert log == [f"User logged in — id='{user.id}'.\n"]

    def test_failed_login_counts_once(
        self,
        service: UserService,
        admin: UserResponse,
        user: UserResponse,
        rival: Rival,
        log: list[str],
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        A block that the database ends runs again without the count before it, which was already
        committed: one failed login, one block and one line in the log.
        """
        repository: UserRepository = service.repository
        real_lock: Callable[[], set[str]] = repository.lock_active_admins
        locks: list[set[str]] = []

        def lock_active_admins() -> set[str]:
            """
            Lock the admins and then, the first time, let the rival take the user and wait for them.

            Returns:
                set[str]: The admins.
            """
            locks.append(real_lock())

            if len(locks) == 1:
                rival.hold(user.id, then=admin.id)

            return locks[-1]

        monkeypatch.setenv("MAX_LOGIN_ATTEMPTS", "2")

        for _ in range(2):
            if repository.get_by_id(user.id)["failed_login_attempts"] == 1:
                monkeypatch.setattr(repository, "lock_active_admins", lock_active_admins)

            with raises(InvalidCredentialsError):
                service.login(user.email, "Wrong@1234", same)

        stored: dict[str, Any] = repository.get_by_id(user.id)

        assert rival.finish() == "ok"
        assert len(locks) == 2
        assert stored["failed_login_attempts"] == 2
        assert stored["is_blocked"]
        assert log == [f"User blocked after 2 failed login attempts — id='{user.id}'.\n"]

    def test_gives_up(self, engine: str, database: Database) -> None:
        """
        After three attempts the error goes on. Any other error is not tried again.
        """
        attempts: list[int] = []

        def fail(error: Exception) -> None:
            """
            Fail.

            Args:
                error (Exception): The error to raise.

            Raises:
                Exception: The error.
            """
            attempts.append(1)

            raise error

        with raises((DeadlockDetected, OperationalError)):
            database.run(lambda: fail(deadlock(engine)))

        assert len(attempts) == 3

        with raises(RuntimeError):
            database.run(lambda: fail(RuntimeError()))

        assert len(attempts) == 4

    def test_every_write_of_the_api_starts_again(
        self,
        engine: str,
        client: TestClient,
        admin: UserResponse,
        user: UserResponse,
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        Each request that writes in a transaction answers as if nothing happened when the first
        attempt is undone at its very end. No password is hashed twice for it.
        """
        pending_faults: list[Exception] = []
        hashes: list[int] = []
        real_transaction: Callable[..., Any] = Database.transaction
        real_hash: Callable[..., bytes] = user_service.hashpw

        @contextmanager
        def transaction(database: Database) -> Iterator[None]:
            """
            Undo the next whole transaction once it has done everything.

            Args:
                database (Database): The database.

            Yields:
                None: Control, inside the transaction.
            """
            is_outermost: bool = not getattr(database._current, "depth", 0)

            with real_transaction(database):
                yield

                if is_outermost and pending_faults:
                    raise pending_faults.pop()

        def hashpw(*arguments: Any) -> bytes:
            """
            Count a hash.

            Args:
                *arguments (Any): The arguments of the real one.

            Returns:
                bytes: The real hash.
            """
            hashes.append(1)

            return real_hash(*arguments)

        monkeypatch.setattr(Database, "transaction", transaction)
        monkeypatch.setattr(user_service, "hashpw", hashpw)

        def call(method: str, path: str, hashed: int = 0, **arguments: Any) -> Any:
            """
            Send a request whose first transaction is undone.

            Args:
                method (str): The method.
                path (str): The path.
                hashed (int): How many passwords it must hash.
                **arguments (Any): The request's body and headers.

            Returns:
                Any: The answer's JSON, or None.
            """
            hashes.clear()
            pending_faults.append(deadlock(engine))

            response: Response = client.request(method, path, **arguments)

            assert response.is_success, (path, response.text)
            assert pending_faults == [], path
            assert len(hashes) == hashed, path

            return response.json() if response.content else None

        login: dict[str, str] = {"username": admin.email, "password": ADMIN_PASSWORD}
        tokens: dict[str, str] = call("POST", "/auth/token", data=login)
        tokens = call("POST", "/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
        headers: dict[str, str] = {"Authorization": f"Bearer {tokens['access_token']}"}

        call("POST", "/users/me/tokens", headers=headers, json={"name": "CI"})

        assert len(client.get("/users/me/tokens", headers=headers).json()["tokens"]) == 1

        created: dict[str, Any] = call(
            "POST", "/users", 1, headers=headers, json={"name": "Pia Nunes", "email": "p@b.com"}
        )
        path: str = f"/users/{created['id']}"
        invite: str = call("POST", f"{path}/invite", headers=headers)["invite"]

        call("POST", "/auth/accept-invite", 1, json={"invite": invite, "password": USER_PASSWORD})
        call("PUT", path, headers=headers, json={"role": "admin", "name": "Pia Lima"})
        call("PATCH", f"{path}/inactivate", headers=headers)
        call("PATCH", f"{path}/reactivate", headers=headers)
        call("DELETE", path, headers=headers)
        call(
            "PUT",
            "/users/me/password",
            1,
            headers=headers,
            json={"current_password": ADMIN_PASSWORD, "new_password": USER_PASSWORD},
        )

        # The fifth wrong password blocks in a transaction of its own, after the count's.
        wrong: dict[str, str] = {"username": user.email, "password": "Wrong@1234"}

        for _ in range(4):
            client.post("/auth/token", data=wrong)

        real_block: Callable[..., None] = UserRepository.block

        def block(repository: UserRepository, user_id: str) -> None:
            """
            Block the user, in a transaction that is undone the first time.

            Args:
                repository (UserRepository): The repository.
                user_id (str): The user.
            """
            real_block(repository, user_id)
            blocks.append(user_id)

            if len(blocks) == 1:
                raise deadlock(engine)

        blocks: list[str] = []

        monkeypatch.setattr(UserRepository, "block", block)

        assert client.post("/auth/token", data=wrong).status_code == 401
        assert blocks == [user.id, user.id]
        assert client.get(f"/users/{user.id}", headers=headers).json()["is_blocked"]


class TestBadServers:
    """
    Tests for a server that went away, never answers or is only slow.
    """

    def test_the_pool_replaces_a_dead_connection(
        self, engine: str, database_url: str, db: Connection
    ) -> None:
        """
        A connection the server closed while it was idle is not lent again.
        """
        pool: Pool = open_pool(database_url)

        try:
            with pool.connection() as connection:
                query: str = "CONNECTION_ID()" if engine == "mysql" else "pg_backend_pid()"
                first: int = connection.execute(f"SELECT {query}").fetchone()[0]

            db.execute(
                f"KILL {first}" if engine == "mysql" else f"SELECT pg_terminate_backend({first})"
            )

            with pool.connection() as connection:
                assert connection.execute(f"SELECT {query}").fetchone()[0] != first
        finally:
            pool.close()

    @mark.parametrize("scheme", ["postgresql", "mysql"])
    def test_the_pool_gives_up(self, scheme: str, monkeypatch: MonkeyPatch) -> None:
        """
        With no server, startup fails once the timeout is over, after trying more than once.
        """
        for module in (mysql, postgresql):
            monkeypatch.setattr(module, "POOL_TIMEOUT_SECONDS", 1.5)

        start: float = monotonic()

        with raises((*UNAVAILABLE_ERRORS, PoolTimeout)):
            open_pool(f"{scheme}://nobody:pw@127.0.0.1:1/none")

        assert monotonic() - start > 1

    @mark.parametrize("scheme", ["postgresql", "mysql"])
    def test_gives_up_a_server_that_never_answers(self, scheme: str) -> None:
        """
        A server that accepts the connection and says nothing is given up at the timeout.
        """
        with socket.create_server(("127.0.0.1", 0)) as server:
            url: str = f"{scheme}://nobody:pw@127.0.0.1:{server.getsockname()[1]}/none"
            start: float = monotonic()

            with raises(UNAVAILABLE_ERRORS):
                engine_for(url).connect(url, 2)

            assert monotonic() - start < 5

    def test_a_slow_query_is_not_cut(self, engine: str, database_url: str) -> None:
        """
        The timeout is for the login: a query may take longer than it.
        """
        sleep: str = "SLEEP(2.2)" if engine == "mysql" else "pg_sleep(2.2)"

        with engine_for(database_url).connect(database_url, 2) as connection:
            assert connection.execute(f"SELECT 1, {sleep}").fetchone()[0] == 1


class TestMySQLUrl:
    """
    Tests for a DATABASE_URL that points to MySQL.
    """

    def test_parts(self) -> None:
        """
        Each part is decoded, and the port is optional. The password stays out of the repr.
        """
        address: MySQLAddress = parse_mysql_url("mysql://a%40b:p%2Fw%25@[::1]/users")

        assert address == MySQLAddress("::1", 3306, "a@b", "p/w%", "users")
        assert parse_mysql_url("mysql://app:pw@db:3307/users").port == 3307
        assert "p/w%" not in repr(address)

    @mark.parametrize(
        "url",
        [
            "mysql://app:s3cret@db",
            "mysql://app:s3cret@db/",
            "mysql://app:s3cret@/users",
            "mysql://:s3cret@db/users",
            "mysql://app:s3cret@db:port/users",
            "mysql://app:s3cret@db:99999/users",
            "mysql://app:s3cret@db/users/more",
            "mysql://app:s3cret%zz@db/users",
            "mysql://app:s3cret%ff@db/users",
            "mysql://app:s3cret#1@db/users",
            "mysql://app:s3cret@[db/users",
            "mysql://app:s3cret@db/users?ssl-mode=VERIFY_IDENTITY",
        ],
    )
    def test_invalid(self, monkeypatch: MonkeyPatch, url: str) -> None:
        """
        A wrong URL stops the startup with a message that quotes nothing of it, and so does one with
        an option, which would otherwise be ignored.
        """
        monkeypatch.setenv("DATABASE_URL", url)

        with raises(ConfigurationError, match="for MySQL|valid MySQL URL") as caught:
            load_database_url()

        assert "s3cret" not in str(caught.value)
        assert caught.value.__cause__ is None

    def test_missing_ca_file(self, monkeypatch: MonkeyPatch, tmp_path: Path) -> None:
        """
        A CA file that is not there stops the startup, instead of a connection with no check.
        """
        monkeypatch.setenv("DATABASE_URL", "mysql://app:pw@db/users")

        assert load_database_url() == "mysql://app:pw@db/users"

        monkeypatch.setenv("MYSQL_SSL_CA", str(tmp_path / "ca.pem"))

        with raises(ConfigurationError, match="MYSQL_SSL_CA"):
            load_database_url()


@mark.only_on("postgresql")
class TestPostgreSQLSession:
    """
    Tests for what a connection sets by itself, on a database whose defaults are the opposite.
    """

    @fixture()
    def hostile_url(self, empty_database_url: str) -> str:
        """
        A migrated database of its own, with another isolation level and time zone by default.

        Args:
            empty_database_url (str): A new database, dropped after the test.

        Returns:
            str: Its URL.
        """
        upgrade(empty_database_url)

        with open_connection(empty_database_url) as admin:
            name: str = admin.execute("SELECT current_database()").fetchone()[0]

            admin.execute(
                f"ALTER DATABASE {name} SET default_transaction_isolation = 'repeatable read'"
            )
            admin.execute(f"ALTER DATABASE {name} SET TimeZone = 'Asia/Tokyo'")

        return empty_database_url

    def test_whatever_the_server_says(self, hostile_url: str) -> None:
        """
        The pool's connections and the scripts' are in READ COMMITTED and in UTC. A snapshot still
        asks for its own level.
        """
        pool: Pool = open_pool(hostile_url)

        try:
            with pool.connection() as pooled, open_connection(hostile_url) as single:
                for connection in (pooled, single):
                    for setting, expected in (
                        ("transaction_isolation", "read committed"),
                        ("default_transaction_isolation", "read committed"),
                        ("TimeZone", "UTC"),
                    ):
                        assert connection.execute(f"SHOW {setting}").fetchone() == (expected,)

                database: Database = database_on(single)

                with database.snapshot():
                    level: dict[str, Any] | None = database.fetch_one("SHOW transaction_isolation")

                assert level == {"transaction_isolation": "repeatable read"}
        finally:
            pool.close()

    def test_a_request_that_waited_reads_the_new_row(self, hostile_url: str) -> None:
        """
        A transaction that waited for a lock goes on with the row as it is now. In REPEATABLE READ,
        PostgreSQL would end it with an error, and the request with a 500.
        """
        with open_connection(hostile_url) as first, open_connection(hostile_url) as second:
            users: UserRepository = UserRepository(database_on(first))
            others: UserRepository = UserRepository(database_on(second))
            user_id: str = users.create("Bia Souza", "bia@example.com", "hash")["id"]
            states: list[bool] = []

            def read_then_lock() -> None:
                """
                Read the user, as every request does, and then wait for their row.
                """
                others.get_by_id(user_id)
                has_read.set()
                states.append(others.lock(user_id)["is_blocked"])

            has_read: Event = Event()

            with users.transaction():
                users.block(user_id)
                waiting: Attempt = Attempt(lambda: others.run(read_then_lock))

                assert has_read.wait(10)
                assert waiting.is_waiting()

            assert waiting.finish() == "ok"
            assert states == [True]


@mark.only_on("mysql")
class TestMySQLSession:
    """
    Tests for what a connection sets by itself.
    """

    def test_whatever_the_server_says(self, database_url: str) -> None:
        """
        The isolation level, the SQL mode, the time zone and the collation do not come from the
        server's configuration.
        """
        settings: dict[str, str] = {
            "transaction_isolation": "'REPEATABLE-READ'",
            "sql_mode": "'ANSI_QUOTES,NO_BACKSLASH_ESCAPES'",
            "time_zone": "'+05:00'",
            "collation_server": "'latin1_swedish_ci'",
        }
        names: str = ", ".join(f"@@{name}" for name in settings)

        with open_connection(database_url) as admin:
            row: tuple[Any, ...] = admin.execute(
                f"SELECT {names.replace('@@', '@@GLOBAL.')}"
            ).fetchone()
            before: dict[str, str] = dict(zip(settings, row, strict=True))

            try:
                for name, value in settings.items():
                    admin.execute(f"SET GLOBAL {name} = {value}")

                with open_connection(database_url) as connection:
                    session: tuple[Any, ...] = connection.execute(
                        "SELECT @@transaction_isolation, @@sql_mode, @@time_zone, "
                        "@@collation_connection, '\\\\'"
                    ).fetchone()
            finally:
                for name, value in before.items():
                    admin.execute(f"SET GLOBAL {name} = %s", [value])

        assert session[0] == "READ-COMMITTED"
        assert "STRICT_ALL_TABLES" in session[1]
        assert "NO_BACKSLASH_ESCAPES" not in session[1]
        assert "ANSI_QUOTES" not in session[1]
        assert session[2:] == ("+00:00", "utf8mb4_0900_bin", "\\")

    def test_matched_rows_are_counted(self, database: Database, user: UserResponse) -> None:
        """
        An UPDATE that changes nothing still counts the row it found, as in PostgreSQL.
        """
        query: Final = "UPDATE users SET role = 'user' WHERE id = %s"

        assert database.execute(query, [UUID(user.id)]) == 1

    def test_times(self, db: Connection, user: UserResponse) -> None:
        """
        A time is stored in UTC with its microseconds, from any time zone, and past 2038. One
        without a time zone is refused.
        """
        time: datetime = datetime.fromisoformat("2099-01-01T09:30:00.000001-03:00")

        db.execute("UPDATE users SET created_at = %s", [time])

        assert db.execute("SELECT created_at, CAST(created_at AS CHAR) FROM users").fetchone() == (
            time,
            "2099-01-01 12:30:00.000001",
        )

        with raises(ValueError):
            db.execute("UPDATE users SET created_at = %s", [datetime(2026, 1, 1)])

    def test_an_error_does_not_show_the_password(self, database_url: str) -> None:
        """
        A refused login and an unreachable server say so without the password.
        """
        for url in (
            database_url.replace("root:test@", "root:s3cret@").replace(":dum-ci-only@", ":s3cret@"),
            "mysql://nobody:s3cret@127.0.0.1:1/none",
        ):
            with raises(OperationalError) as caught:
                open_connection(url)

            assert "s3cret" not in str(caught.value)


@mark.only_on("mysql")
class TestMySQLMigrations:
    """
    Tests for migrations that stop halfway: MySQL keeps what they had already done.
    """

    def test_first_revision(self, empty_database_url: str, monkeypatch: MonkeyPatch) -> None:
        """
        A run that fails between two tables leaves the first one, and the next run finishes.
        """
        real: Callable[[str, str], None] = mysql_ddl.create_table

        def fail_on_the_second(name: str, columns: str) -> None:
            """
            Create only the first table.

            Args:
                name (str): The table.
                columns (str): Its columns.

            Raises:
                RuntimeError: On any other table.
            """
            if name != "users":
                raise RuntimeError("lost power")

            real(name, columns)

        with monkeypatch.context() as patch, raises(RuntimeError):
            patch.setattr(mysql_ddl, "create_table", fail_on_the_second)
            upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == {"alembic_version", "users"}

        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES

    def test_later_revisions(self, empty_database_url: str) -> None:
        """
        A revision whose changes are there, but not its version, is finished, up and down.
        """
        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            connection.execute("UPDATE alembic_version SET version_num = '0001'")
            connection.execute("DROP TABLE user_invites")

        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES

            connection.execute("DROP TABLE user_invites")
            connection.execute("ALTER TABLE users DROP COLUMN is_pending")

        command.downgrade(alembic_config(empty_database_url), "0002")

        with open_connection(empty_database_url) as connection:
            assert "is_pending" not in columns(connection, "users")

        downgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == {"alembic_version"}

    def test_a_table_of_something_else(self, empty_database_url: str) -> None:
        """
        A `users` table that the migrations did not make is not taken for theirs.
        """
        with open_connection(empty_database_url) as connection:
            connection.execute("CREATE TABLE users (id INTEGER PRIMARY KEY)")

        with raises(AlchemyOperationalError, match="already exists"):
            upgrade(empty_database_url)


def issue_certificate(
    directory: Path, name: str, issuer: tuple[x509.Certificate, EllipticCurvePrivateKey] | None
) -> tuple[x509.Certificate, EllipticCurvePrivateKey]:
    """
    Write a certificate and its key.

    Args:
        directory (Path): Where to write `{name}.pem` and `{name}-key.pem`.
        name (str): The file name, and the name in the certificate.
        issuer (tuple[x509.Certificate, EllipticCurvePrivateKey] | None): The CA that signs it; None
            for a CA of its own.

    Returns:
        tuple[x509.Certificate, EllipticCurvePrivateKey]: The certificate and the key.
    """
    key: EllipticCurvePrivateKey = generate_private_key(SECP256R1())
    subject: x509.Name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now: datetime = datetime.now(UTC)
    builder: x509.CertificateBuilder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer[0].subject if issuer else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=issuer is None, path_length=None), critical=True)
    )

    if issuer is not None:
        builder = builder.add_extension(
            x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False
        )

    certificate: x509.Certificate = builder.sign(issuer[1] if issuer else key, SHA256())

    (directory / f"{name}.pem").write_bytes(certificate.public_bytes(Encoding.PEM))
    (directory / f"{name}-key.pem").write_bytes(
        key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    )

    return certificate, key


@fixture(scope="module")
def certificates(tmp_path_factory: TempPathFactory) -> Path:
    """
    The server's certificate and its CA (`ca`), and a CA that signed nothing (`other`).

    Args:
        tmp_path_factory (TempPathFactory): pytest's temporary directories.

    Returns:
        Path: Their directory.
    """
    directory: Path = tmp_path_factory.mktemp("tls")

    issue_certificate(directory, "server", issue_certificate(directory, "ca", None))
    issue_certificate(directory, "other", None)
    directory.chmod(0o755)  # the server is another user in its container

    return directory


@fixture(scope="module")
def server_url(engine: str, certificates: Path) -> Iterator[str]:
    """
    A server with the test certificate, which refuses a connection without TLS.

    Args:
        engine (str): The engine, so that these tests run for MySQL only.
        certificates (Path): The certificates.

    Yields:
        str: Its URL, on `localhost`.
    """
    container: MySqlContainer = MySqlContainer(MYSQL_IMAGE, username="root")

    container.with_volume_mapping(str(certificates), "/tls", "ro")
    container.with_command(
        "--ssl-ca=/tls/ca.pem --ssl-cert=/tls/server.pem --ssl-key=/tls/server-key.pem "
        "--require-secure-transport=ON"
    )

    with container:
        yield f"mysql://root:test@localhost:{container.get_exposed_port(3306)}/test"


@mark.only_on("mysql")
class TestMySQLTls:
    """
    Tests for MYSQL_SSL_CA, on a server whose certificate a test CA signed for `localhost`.
    """

    def test_checked(self, server_url: str, certificates: Path, monkeypatch: MonkeyPatch) -> None:
        """
        The right CA and the right name connect, through the pool and the migrations too.
        """
        monkeypatch.setenv("MYSQL_SSL_CA", str(certificates / "ca.pem"))
        upgrade(server_url)

        pool: Pool = open_pool(server_url)

        with pool.connection() as connection:
            cipher: tuple[Any, ...] = connection.execute(
                "SHOW SESSION STATUS LIKE 'Ssl_cipher'"
            ).fetchone()

        pool.close()

        assert cipher[1]

    def test_not_checked(self, server_url: str) -> None:
        """
        Without the variable the connection is encrypted, and whoever answers is trusted.
        """
        open_connection(server_url).close()

    @mark.parametrize(("ca", "host"), [("other", "localhost"), ("ca", "127.0.0.1")])
    def test_refused(
        self, server_url: str, certificates: Path, monkeypatch: MonkeyPatch, ca: str, host: str
    ) -> None:
        """
        Another CA, or a name that is not in the certificate, is refused.
        """
        monkeypatch.setenv("MYSQL_SSL_CA", str(certificates / f"{ca}.pem"))

        with raises(Error, match="CERTIFICATE_VERIFY_FAILED"):
            open_connection(server_url.replace("@localhost:", f"@{host}:"))


@mark.only_on("mysql")
def test_mysql_without_tls(engine: str, monkeypatch: MonkeyPatch) -> None:
    """
    A server without TLS is refused every time, with what to do about it, even when it remembers the
    user and would let them in without the part of the login that needs TLS.
    """
    container: MySqlContainer = MySqlContainer(MYSQL_IMAGE, username="root")

    container.with_command("--tls-version=")

    with container:
        port: int = container.get_exposed_port(3306)
        url: str = f"mysql://root:test@127.0.0.1:{port}/test"

        with raises(ConfigurationError, match="TLS"):
            open_pool(url)

        # The server remembers the user from here on. This login needs the `cryptography` package.
        connect(host="127.0.0.1", port=port, user="root", password="test").close()

        with raises(ConfigurationError, match="TLS"):
            open_connection(url)

        monkeypatch.setenv("DATABASE_URL", url)

        with raises(SystemExit):
            migrate.main()
