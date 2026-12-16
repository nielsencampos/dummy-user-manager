"""
Pytest Fixtures

Shared fixtures available to all test modules.

Every test that touches the database runs twice, on a real PostgreSQL and on a real MySQL;
`--engine` picks one. The servers are the ones in TEST_DATABASE_URL and TEST_MYSQL_DATABASE_URL when
those are set (CI's service containers), otherwise throwaway containers started once per session
through testcontainers, from the pinned images. The schema comes from the Alembic migrations, and
every test starts from empty tables.

With `--api go` the tests of the MCP server talk to the Go API, built from go/ on the spot, instead
of the Python one. No other test looks at that option.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager, nullcontext, suppress
from datetime import UTC, datetime, timedelta
from hashlib import sha1
from os import environ, getenv
from pathlib import Path
from socket import socket
from subprocess import Popen, run
from time import sleep
from typing import Final
from uuid import uuid4

from bcrypt import gensalt
from fastapi.testclient import TestClient
from httpx2 import (
    ASGITransport,
    AsyncBaseTransport,
    AsyncHTTPTransport,
    ConnectError,
    MockTransport,
    Request,
    Response,
)
from httpx2 import get as http_get
from hypothesis import HealthCheck, settings
from pytest import (
    FixtureRequest,
    Mark,
    Metafunc,
    MonkeyPatch,
    Parser,
    TempPathFactory,
    fixture,
)
from sqlalchemy.engine import make_url
from testcontainers.community.mysql import MySqlContainer
from testcontainers.community.postgres import PostgresContainer

from dummy_user_manager._scripts import seed
from dummy_user_manager.api.dependencies import (
    get_auth_settings,
    get_breach_check_mode,
    get_db,
    get_pwned_passwords_client,
)
from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import AuthSettings, BreachCheckMode
from dummy_user_manager.db import Connection, Database, Engine, engine_for, get_connection, upgrade
from dummy_user_manager.db.engines.mysql import MySQL, MySQLConnection
from dummy_user_manager.db.engines.postgresql import PostgreSQL
from dummy_user_manager.main import app
from dummy_user_manager.repositories import (
    InviteRepository,
    PersonalTokenRepository,
    RefreshTokenRepository,
    UserRepository,
)
from dummy_user_manager.schemas import Role, UserCreate, UserResponse
from dummy_user_manager.services import (
    AuthService,
    InviteService,
    PersonalTokenService,
    TokenService,
    UserService,
    user_service,
)

ROOT: Final[Path] = Path(__file__).parents[1]
# The image of docker/docker-compose.yml, the Helm chart's values.yaml and CI's service container.
POSTGRES_IMAGE: Final[str] = (
    "postgres:19.0-alpine3.25"
    "@sha256:5ff02674c0b20dbb699e58729e56619dec69c9f3f691f303b629c0326f552c89"
)
# The same for MySQL: CI's other service container and the QA.
MYSQL_IMAGE: Final[str] = (
    "mysql:9.7.4@sha256:2649e23cc0ddb47550b1d4159662390e43a2326a190ae40365479ef94bded9c0"
)
ENGINES: Final[tuple[str, ...]] = ("postgresql", "mysql")

# Hypothesis: fewer examples locally, more in CI (GitHub Actions sets CI=true). No deadline: a
# shared runner's pauses are not the code's. A failure prints the blob that replays it.
settings.register_profile("dev", max_examples=50, deadline=None)
settings.register_profile(
    "ci",
    max_examples=200,
    deadline=None,
    print_blob=True,
    suppress_health_check=[HealthCheck.too_slow],
)
settings.load_profile("ci" if getenv("CI") else "dev")

TEST_SETTINGS: AuthSettings = AuthSettings(
    secret_key="test-secret-key-that-is-long-enough-for-hs256-0123456789",
    access_token_minutes=15,
    refresh_token_days=7,
)
ADMIN_PASSWORD: str = "Admin@1234"
USER_PASSWORD: str = "User@12345"
BREACHED_PASSWORD: str = "Password1!"


def pytest_addoption(parser: Parser) -> None:
    """
    Add the --record-cases option (see test_contract.py), the --engine one and the --api one.

    Args:
        parser (Parser): pytest's option parser.
    """
    parser.addoption(
        "--record-cases",
        action="store_true",
        help="Write the answers the app gives now into api/cases/, instead of checking them.",
    )
    parser.addoption(
        "--engine",
        choices=ENGINES,
        help="Run the tests that use a database on this one only, instead of on both.",
    )
    parser.addoption(
        "--api",
        choices=("python", "go"),
        default="python",
        help="The API behind the MCP server, in its tests. The Go one needs Go installed.",
    )


def pytest_generate_tests(metafunc: Metafunc) -> None:
    """
    Run every test that uses a database once per engine.

    Args:
        metafunc (Metafunc): The test function.
    """
    if "engine" in metafunc.fixturenames:
        chosen: str | None = metafunc.config.getoption("--engine")
        only_on: Mark | None = metafunc.definition.get_closest_marker("only_on")
        # Recording writes each case once. The answers are PostgreSQL's: MySQL only has to match.
        recording: bool = bool(metafunc.config.getoption("--record-cases"))

        engines: list[str] = [
            name
            for name in (ENGINES[:1] if recording else ENGINES)
            if chosen in (None, name) and (only_on is None or name in only_on.args)
        ]

        metafunc.parametrize(
            "engine",
            engines,
            indirect=True,
            scope="session",
        )


@fixture(scope="session", autouse=True)
def cheap_passwords() -> Iterator[None]:
    """
    Hash the tests' passwords at bcrypt's lowest cost. At the real one, hashing takes most of the
    suite's time. A test of the cost itself puts the real `gensalt` back.

    Yields:
        None: Control, with the cheap hashes.
    """
    with MonkeyPatch.context() as patch:
        for module in (user_service, seed):
            patch.setattr(module, "gensalt", lambda: gensalt(4))

        yield


def sha1_hex(password: str) -> str:
    """
    Return the uppercase SHA-1 hex digest of a password, as the Pwned Passwords API uses.

    Args:
        password (str): The plain-text password.

    Returns:
        str: The 40 hex characters.
    """
    # The range API's format, as in PwnedPasswordsClient; not password storage (see the comment
    # there on the CodeQL alert).
    # codeql[py/weak-sensitive-data-hashing]
    return sha1(password.encode(), usedforsecurity=False).hexdigest().upper()


def same(user: UserResponse) -> UserResponse:
    """
    Return the user: the start_session of a login whose tokens do not matter to the test.

    Args:
        user (UserResponse): The user who logged in.

    Returns:
        UserResponse: The same user.
    """
    return user


class PwnedRange:
    """
    A fake Pwned Passwords range API, for a mocked transport: it records every request and
    answers like the real one, padding included, or fails when told to.
    """

    def __init__(self) -> None:
        """
        Start with BREACHED_PASSWORD as the only breached password, and no failure.
        """
        self.breached: set[str] = {BREACHED_PASSWORD}
        self.padded: set[str] = set()
        self.failure: Exception | int | None = None
        self.requests: list[Request] = []

    def __call__(self, request: Request) -> Response:
        """
        Answer a range request.

        Args:
            request (Request): The request the client sent.

        Returns:
            Response: The suffixes for the prefix, one `SUFFIX:COUNT` per line, or the failure
                status.

        Raises:
            Exception: The failure, when it is an exception.
        """
        self.requests.append(request)

        if isinstance(self.failure, Exception):
            raise self.failure

        if isinstance(self.failure, int):
            return Response(self.failure)

        prefix: str = request.url.path.rsplit("/", 1)[-1]
        entries: list[tuple[str, int]] = [(p, 3861493) for p in self.breached] + [
            (p, 0) for p in self.padded
        ]
        lines: list[str] = [
            f"{sha1_hex(p)[5:]}:{count}" for p, count in entries if sha1_hex(p)[:5] == prefix
        ]

        lines.append(f"{'0' * 35}:0")  # padding the real API adds

        return Response(200, text="\r\n".join(lines))


class Clock:
    """
    A clock tests can move, so token expiration is tested without waiting.
    """

    def __init__(self) -> None:
        """
        Start the clock at a fixed UTC time.
        """
        self.current: datetime = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        """
        Return the clock's current time.

        Returns:
            datetime: The current UTC time.
        """
        return self.current

    def advance(self, **delta: float) -> None:
        """
        Move the clock forward.

        Args:
            **delta (float): Keyword arguments for timedelta, such as minutes=16.
        """
        self.current += timedelta(**delta)


@fixture(scope="session")
def engine(request: FixtureRequest) -> str:
    """
    The database the test runs on: see pytest_generate_tests().

    Args:
        request (FixtureRequest): pytest's request fixture.

    Returns:
        str: `postgresql` or `mysql`.
    """
    return request.param


@contextmanager
def migrated_server(variable: str, container: MySqlContainer | PostgresContainer) -> Iterator[str]:
    """
    Give a database migrated to the latest revision, on the server in an environment variable, or
    on a throwaway container without it.

    Args:
        variable (str): The variable with the server's URL.
        container (MySqlContainer | PostgresContainer): The container, not started.

    Yields:
        str: The database's URL.
    """
    url: str | None = getenv(variable)

    if url:
        upgrade(url)

        yield url

        return

    with container:
        url = container.get_connection_url()
        upgrade(url)

        yield url


@fixture(scope="session")
def postgresql_url() -> Iterator[str]:
    """
    A migrated database on PostgreSQL, started by the first test that needs it.

    Yields:
        str: Its URL.
    """
    container: PostgresContainer = PostgresContainer(POSTGRES_IMAGE, driver=None)

    with migrated_server("TEST_DATABASE_URL", container) as url:
        yield url


@fixture(scope="session")
def mysql_url() -> Iterator[str]:
    """
    The same on MySQL. The user is root, since the tests create databases.

    Yields:
        str: Its URL.
    """
    container: MySqlContainer = MySqlContainer(MYSQL_IMAGE, username="root")

    with migrated_server("TEST_MYSQL_DATABASE_URL", container) as url:
        yield url


@fixture(scope="session")
def database_url(engine: str, request: FixtureRequest) -> str:
    """
    A database migrated to the latest revision, for the whole session.

    Args:
        engine (str): The database to use.
        request (FixtureRequest): pytest's request fixture.

    Returns:
        str: Its URL.
    """
    return request.getfixturevalue(f"{engine}_url")


def open_connection(database_url: str) -> Connection:
    """
    Open a connection to the test database, set up as the application's pool sets them up.

    Args:
        database_url (str): The test database's URL.

    Returns:
        Connection: An autocommit connection. Close it when done.
    """
    return get_connection(database_url)


def limit_lock_wait(connection: Connection) -> None:
    """
    Make a connection give up on a lock after 10 seconds, so that a wrong lock order fails instead
    of hanging.

    Args:
        connection (Connection): The connection.
    """
    connection.execute(
        "SET SESSION innodb_lock_wait_timeout = 10"
        if isinstance(connection, MySQLConnection)
        else "SET lock_timeout = '10s'"
    )


def database_on(connection: Connection) -> Database:
    """
    Build a Database that always lends the same connection and never closes it, so a test shares
    the connection with the code it checks.

    Args:
        connection (Connection): The connection to lend.

    Returns:
        Database: The database, as the repositories take it.
    """
    engine: Engine = MySQL() if isinstance(connection, MySQLConnection) else PostgreSQL()

    return Database(lambda: nullcontext(connection), engine)


@contextmanager
def scratch_database(server_url: str) -> Iterator[str]:
    """
    Create a new, empty database on a server (no migrations run), dropped at the end of the block.

    Args:
        server_url (str): The URL of any database on the server.

    Yields:
        str: The new database's URL.
    """
    name: str = f"scratch_{uuid4().hex}"
    force: str = "" if engine_for(server_url).name == "mysql" else " WITH (FORCE)"

    with open_connection(server_url) as admin:
        admin.execute(f"CREATE DATABASE {name}")

    try:
        yield make_url(server_url).set(database=name).render_as_string(hide_password=False)
    finally:
        with open_connection(server_url) as admin:
            admin.execute(f"DROP DATABASE {name}{force}")


@fixture()
def empty_database_url(database_url: str) -> Iterator[str]:
    """
    A new, empty database on the test server (no migrations run), dropped after the test.

    Args:
        database_url (str): The session's database URL, whose server hosts the new database.

    Yields:
        str: The new database's URL.
    """
    with scratch_database(database_url) as url:
        yield url


@fixture()
def db(database_url: str) -> Iterator[Connection]:
    """
    A connection to the test database; the tables are emptied after the test.

    Args:
        database_url (str): The session's database URL.

    Yields:
        Connection: An autocommit connection, as the application's pool hands out.
    """
    connection: Connection = open_connection(database_url)

    try:
        yield connection
    finally:
        connection.execute("ROLLBACK")
        connection.execute("DELETE FROM users")  # the rest goes with them
        connection.close()


@fixture()
def database(db: Connection) -> Database:
    """
    The Database the repositories share, on the test connection.

    Args:
        db (Connection): The test database connection fixture.

    Returns:
        Database: The database.
    """
    return database_on(db)


@fixture()
def repository(database: Database) -> UserRepository:
    """
    UserRepository wired to the test database.

    Args:
        database (Database): The test Database fixture.

    Returns:
        UserRepository: A repository backed by the test database.
    """
    return UserRepository(database)


@fixture()
def token_repository(database: Database) -> RefreshTokenRepository:
    """
    RefreshTokenRepository wired to the test database.

    Args:
        database (Database): The test Database fixture.

    Returns:
        RefreshTokenRepository: A repository backed by the test database.
    """
    return RefreshTokenRepository(database)


@fixture()
def invite_repository(database: Database) -> InviteRepository:
    """
    InviteRepository wired to the test database.

    Args:
        database (Database): The test Database fixture.

    Returns:
        InviteRepository: A repository backed by the test database.
    """
    return InviteRepository(database)


@fixture()
def service(
    repository: UserRepository,
    token_repository: RefreshTokenRepository,
    invite_repository: InviteRepository,
) -> UserService:
    """
    UserService wired to the test repositories.

    Args:
        repository (UserRepository): User repository fixture.
        token_repository (RefreshTokenRepository): Token repository fixture.
        invite_repository (InviteRepository): Invite repository fixture.

    Returns:
        UserService: A service backed by the test repositories.
    """
    return UserService(repository, token_repository, invite_repository)


@fixture()
def pwned_range() -> PwnedRange:
    """
    The fake Pwned Passwords range API.

    Returns:
        PwnedRange: The fake, with BREACHED_PASSWORD breached.
    """
    return PwnedRange()


@fixture()
def pwned(pwned_range: PwnedRange) -> Iterator[PwnedPasswordsClient]:
    """
    A Pwned Passwords client whose requests go to the fake, never to the network.

    Args:
        pwned_range (PwnedRange): The fake range API.

    Yields:
        PwnedPasswordsClient: The client.
    """
    client: PwnedPasswordsClient = PwnedPasswordsClient(MockTransport(pwned_range))

    yield client

    client.close()


@fixture()
def clock() -> Clock:
    """
    A movable clock for the token service.

    Returns:
        Clock: The clock, at a fixed start time.
    """
    return Clock()


@fixture()
def token_service(token_repository: RefreshTokenRepository, clock: Clock) -> TokenService:
    """
    TokenService with the test settings and the movable clock.

    Args:
        token_repository (RefreshTokenRepository): Token repository fixture.
        clock (Clock): The movable clock.

    Returns:
        TokenService: The service.
    """
    return TokenService(TEST_SETTINGS, token_repository, now=clock)


@fixture()
def personal_token_service(database: Database, clock: Clock) -> PersonalTokenService:
    """
    PersonalTokenService on the test database, with the movable clock.

    Args:
        database (Database): The test Database fixture.
        clock (Clock): The movable clock.

    Returns:
        PersonalTokenService: The service.
    """
    return PersonalTokenService(PersonalTokenRepository(database), UserRepository(database), clock)


@fixture()
def invite_service(
    service: UserService, invite_repository: InviteRepository, clock: Clock
) -> InviteService:
    """
    InviteService on the test database, with the movable clock.

    Args:
        service (UserService): User service fixture.
        invite_repository (InviteRepository): Invite repository fixture.
        clock (Clock): The movable clock.

    Returns:
        InviteService: The service.
    """
    return InviteService(service, invite_repository, clock)


@fixture()
def auth_service(
    service: UserService,
    token_service: TokenService,
    personal_token_service: PersonalTokenService,
) -> AuthService:
    """
    AuthService wired to the test services.

    Args:
        service (UserService): User service fixture.
        token_service (TokenService): Token service fixture.
        personal_token_service (PersonalTokenService): Personal token service fixture.

    Returns:
        AuthService: The service.
    """
    return AuthService(service, token_service, personal_token_service)


@fixture()
def admin(service: UserService) -> UserResponse:
    """
    An active admin.

    Args:
        service (UserService): User service fixture.

    Returns:
        UserResponse: The admin.
    """
    return service.create_admin(
        UserCreate(name="Ana Admin", email="admin@example.com", password=ADMIN_PASSWORD)
    )


@fixture()
def user(service: UserService) -> UserResponse:
    """
    An active user with the user role.

    Args:
        service (UserService): User service fixture.

    Returns:
        UserResponse: The user.
    """
    return service.create_user(
        UserCreate(
            name="Bia Souza", email="bia@example.com", password=USER_PASSWORD, role=Role.USER
        )
    )


@fixture()
def pending(service: UserService) -> UserResponse:
    """
    A user created without a password, with no invite yet.

    Args:
        service (UserService): User service fixture.

    Returns:
        UserResponse: The user.
    """
    return service.create_user(UserCreate(name="Pia Nunes", email="pia@example.com"))


@fixture()
def client(database: Database, pwned: PwnedPasswordsClient) -> Iterator[TestClient]:
    """
    TestClient for the app, on the test database and the test settings, with the breached
    password check enforced against the fake range API.

    The lifespan does not run (no `with`), so no pool, DATABASE_URL or JWT_SECRET_KEY are needed.

    Args:
        database (Database): The test Database fixture, shared with the other fixtures so tests can
            arrange data through the services.
        pwned (PwnedPasswordsClient): The client on the fake range API.

    Yields:
        TestClient: The client.
    """
    app.dependency_overrides[get_db] = lambda: database
    app.dependency_overrides[get_auth_settings] = lambda: TEST_SETTINGS
    app.dependency_overrides[get_pwned_passwords_client] = lambda: pwned
    app.dependency_overrides[get_breach_check_mode] = lambda: BreachCheckMode.ENFORCE

    yield TestClient(app)

    app.dependency_overrides.clear()


class LiveTransport(AsyncBaseTransport):
    """
    Sends requests to a real server, whatever the host in their URL. Each one has its own
    connection: the MCP tests run several event loops, and a connection belongs to one.
    """

    def __init__(self, port: int) -> None:
        """
        Initialize the transport.

        Args:
            port (int): The server's port on this machine.
        """
        self.port: int = port

    async def handle_async_request(self, request: Request) -> Response:
        """
        Send a request and read the whole answer.

        Args:
            request (Request): The request.

        Returns:
            Response: The answer.
        """
        async with AsyncHTTPTransport() as transport:
            answer: Response = await transport.handle_async_request(
                Request(
                    request.method,
                    request.url.copy_with(host="127.0.0.1", port=self.port),
                    headers=request.headers,
                    content=await request.aread(),
                )
            )
            await answer.aread()

        return answer


@fixture(scope="session")
def go_api(tmp_path_factory: TempPathFactory) -> Path:
    """
    The Go API, built from go/.

    Args:
        tmp_path_factory (TempPathFactory): pytest's temporary directories.

    Returns:
        Path: The binary.
    """
    binary: Path = tmp_path_factory.mktemp("go") / "api"

    run(["go", "build", "-o", str(binary), "./cmd/api"], cwd=ROOT / "go", check=True)

    return binary


@fixture(scope="session")
def go_transport(go_api: Path, database_url: str) -> Iterator[LiveTransport]:
    """
    The Go API, running on the test database.

    Args:
        go_api (Path): The binary.
        database_url (str): The session's database URL.

    Yields:
        LiveTransport: The way to it.
    """
    with socket() as free:
        free.bind(("127.0.0.1", 0))
        port: int = free.getsockname()[1]

    settings: dict[str, str] = {
        "DATABASE_URL": database_url,
        "PORT": str(port),
        "JWT_SECRET_KEY": TEST_SETTINGS.secret_key,
        "BREACHED_PASSWORD_CHECK": "off",
    }

    with Popen([str(go_api)], env={**environ, **settings}) as process:
        try:
            for _ in range(100):
                with suppress(ConnectError):
                    http_get(f"http://127.0.0.1:{port}/health")
                    break

                sleep(0.1)

            yield LiveTransport(port)
        finally:
            process.terminate()


class RecordingTransport(AsyncBaseTransport):
    """
    Sends requests to the API and records their method and path.
    """

    def __init__(self, inner: AsyncBaseTransport) -> None:
        """
        Initialize the transport with an empty record.

        Args:
            inner (AsyncBaseTransport): The way to the API.
        """
        self.inner: AsyncBaseTransport = inner
        self.calls: list[str] = []

    async def handle_async_request(self, request: Request) -> Response:
        """
        Record the request and pass it on.

        Args:
            request (Request): The outgoing request.

        Returns:
            Response: The API's response.
        """
        self.calls.append(f"{request.method} {request.url.path}")

        return await self.inner.handle_async_request(request)


@fixture()
def transport(client: TestClient, request: FixtureRequest) -> RecordingTransport:
    """
    The way from the MCP server to the API on the test database: the Python one inside this process,
    or the Go one with `--api go`.

    Args:
        client (TestClient): Sets the Python app's database and settings.
        request (FixtureRequest): pytest's request fixture, for the --api option.

    Returns:
        RecordingTransport: The transport.
    """
    if request.config.getoption("--api") == "go":
        return RecordingTransport(request.getfixturevalue("go_transport"))

    return RecordingTransport(ASGITransport(app=app))
