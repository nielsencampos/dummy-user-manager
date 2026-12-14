"""
Pytest Fixtures

Shared fixtures available to all test modules.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from hashlib import sha1

from duckdb import DuckDBPyConnection, connect
from fastapi.testclient import TestClient
from httpx2 import MockTransport, Request, Response
from pytest import fixture

from dummy_user_manager.api.dependencies import (
    get_auth_settings,
    get_breach_check_mode,
    get_db,
    get_pwned_passwords_client,
)
from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import AuthSettings, BreachCheckMode
from dummy_user_manager.db import create_schema
from dummy_user_manager.main import app
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import Role, UserCreate, UserResponse
from dummy_user_manager.services import AuthService, TokenService, UserService

TEST_SETTINGS: AuthSettings = AuthSettings(
    secret_key="test-secret-key-that-is-long-enough-for-hs256-0123456789",
    access_token_minutes=15,
    refresh_token_days=7,
)
ADMIN_PASSWORD: str = "Admin@1234"
USER_PASSWORD: str = "User@12345"
BREACHED_PASSWORD: str = "Password1!"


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
        Start the clock at a fixed naive UTC time.
        """
        self.current: datetime = datetime(2026, 1, 1, 12, 0, 0)

    def __call__(self) -> datetime:
        """
        Return the clock's current time.

        Returns:
            datetime: The current naive UTC time.
        """
        return self.current

    def advance(self, **delta: float) -> None:
        """
        Move the clock forward.

        Args:
            **delta (float): Keyword arguments for timedelta, such as minutes=16.
        """
        self.current += timedelta(**delta)


@fixture()
def db() -> DuckDBPyConnection:
    """
    In-memory DuckDB connection with the schema created.

    Returns:
        DuckDBPyConnection: An isolated in-memory connection ready for tests.
    """
    connection: DuckDBPyConnection = connect(":memory:")

    create_schema(connection)

    return connection


@fixture()
def repository(db: DuckDBPyConnection) -> UserRepository:
    """
    UserRepository wired to the in-memory database.

    Args:
        db (DuckDBPyConnection): Active in-memory DuckDB connection fixture.

    Returns:
        UserRepository: A repository backed by the in-memory database.
    """
    return UserRepository(db)


@fixture()
def token_repository(db: DuckDBPyConnection) -> RefreshTokenRepository:
    """
    RefreshTokenRepository wired to the in-memory database.

    Args:
        db (DuckDBPyConnection): Active in-memory DuckDB connection fixture.

    Returns:
        RefreshTokenRepository: A repository backed by the in-memory database.
    """
    return RefreshTokenRepository(db)


@fixture()
def service(repository: UserRepository, token_repository: RefreshTokenRepository) -> UserService:
    """
    UserService wired to the in-memory repositories.

    Args:
        repository (UserRepository): In-memory user repository fixture.
        token_repository (RefreshTokenRepository): In-memory token repository fixture.

    Returns:
        UserService: A service backed by the in-memory repositories.
    """
    return UserService(repository, token_repository)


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
        token_repository (RefreshTokenRepository): In-memory token repository fixture.
        clock (Clock): The movable clock.

    Returns:
        TokenService: The service.
    """
    return TokenService(TEST_SETTINGS, token_repository, now=clock)


@fixture()
def auth_service(service: UserService, token_service: TokenService) -> AuthService:
    """
    AuthService wired to the in-memory services.

    Args:
        service (UserService): In-memory user service fixture.
        token_service (TokenService): Token service fixture.

    Returns:
        AuthService: The service.
    """
    return AuthService(service, token_service)


@fixture()
def admin(service: UserService) -> UserResponse:
    """
    An active admin.

    Args:
        service (UserService): In-memory user service fixture.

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
        service (UserService): In-memory user service fixture.

    Returns:
        UserResponse: The user.
    """
    return service.create_user(
        UserCreate(
            name="Bia Souza", email="bia@example.com", password=USER_PASSWORD, role=Role.USER
        )
    )


@fixture()
def client(db: DuckDBPyConnection, pwned: PwnedPasswordsClient) -> Iterator[TestClient]:
    """
    TestClient for the app, on the in-memory database and the test settings, with the breached
    password check enforced against the fake range API.

    The lifespan does not run (no `with`), so no file database and no JWT_SECRET_KEY are needed.

    Args:
        db (DuckDBPyConnection): Active in-memory DuckDB connection fixture, shared with the
            other fixtures so tests can arrange data through the services.
        pwned (PwnedPasswordsClient): The client on the fake range API.

    Yields:
        TestClient: The client.
    """

    def shared_db() -> Iterator[DuckDBPyConnection]:
        """
        Yield the test's in-memory connection without closing it.

        Yields:
            DuckDBPyConnection: The shared connection.
        """
        yield db

    app.dependency_overrides[get_db] = shared_db
    app.dependency_overrides[get_auth_settings] = lambda: TEST_SETTINGS
    app.dependency_overrides[get_pwned_passwords_client] = lambda: pwned
    app.dependency_overrides[get_breach_check_mode] = lambda: BreachCheckMode.ENFORCE

    yield TestClient(app)

    app.dependency_overrides.clear()
