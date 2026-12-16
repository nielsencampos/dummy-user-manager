"""
Breached Password Tests

The Pwned Passwords client (only the 5-character prefix leaves, padding, failures), the
BREACHED_PASSWORD_CHECK modes in UserService (enforce, warn, off, fail-open), the 422 on the
three routes that set a password, and login, which never checks.
"""

from __future__ import annotations

from collections.abc import Iterator
from importlib.metadata import version
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import ConnectTimeout, MockTransport, ReadError, Request, Response
from loguru import logger
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.api.dependencies import get_breach_check_mode
from dummy_user_manager.clients import PwnedPasswordsClient, default_user_agent
from dummy_user_manager.core import (
    BreachCheckMode,
    BreachCheckUnavailableError,
    BreachedPasswordError,
    ConfigurationError,
    IncorrectPasswordError,
    load_breach_check_mode,
)
from dummy_user_manager.repositories import InviteRepository, RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import PasswordChange, UserCreate, UserResponse, UserUpdate
from dummy_user_manager.services import UserService

from .conftest import (
    ADMIN_PASSWORD,
    BREACHED_PASSWORD,
    USER_PASSWORD,
    PwnedRange,
    same,
    sha1_hex,
)

STRONG_PASSWORD: str = "Vq7#kLm2xZ"


def new_user(password: str) -> UserCreate:
    """
    Build a valid UserCreate with the given password.

    Args:
        password (str): The password.

    Returns:
        UserCreate: The payload.
    """
    return UserCreate(name="Caio Lima", email="caio@example.com", password=password)


def checked_service(
    repository: UserRepository,
    token_repository: RefreshTokenRepository,
    pwned: PwnedPasswordsClient,
    mode: BreachCheckMode,
) -> UserService:
    """
    Build a UserService with the breached password check in the given mode.

    Args:
        repository (UserRepository): User repository.
        token_repository (RefreshTokenRepository): Token repository.
        pwned (PwnedPasswordsClient): The client on the fake range API.
        mode (BreachCheckMode): The mode.

    Returns:
        UserService: The service.
    """
    return UserService(
        repository, token_repository, InviteRepository(repository.database), pwned, mode
    )


@fixture()
def logs() -> Iterator[list[str]]:
    """
    Capture every log line, DEBUG and up.

    Yields:
        list[str]: The formatted lines, filled as the test runs.
    """
    messages: list[str] = []
    sink_id: int = logger.add(lambda message: messages.append(str(message)), level="DEBUG")

    yield messages

    logger.remove(sink_id)


def bearer(client: TestClient, email: str, password: str) -> dict[str, str]:
    """
    Log in and return the Authorization header for the access token.

    Args:
        client (TestClient): The test client.
        email (str): The user's email.
        password (str): The user's password.

    Returns:
        dict[str, str]: The header.
    """
    response: Response = client.post("/auth/token", data={"username": email, "password": password})

    return {"Authorization": f"Bearer {response.json()['access_token']}"}


class TestClientGateway:
    """
    Tests for PwnedPasswordsClient against the fake range API.
    """

    def test_only_the_prefix_leaves(
        self, pwned: PwnedPasswordsClient, pwned_range: PwnedRange
    ) -> None:
        """
        The request carries the first 5 hex characters of the SHA-1 and nothing else of the
        password: not the password, not the rest of the hash.

        Args:
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
        """
        digest: str = sha1_hex(STRONG_PASSWORD)

        pwned.is_breached(STRONG_PASSWORD)

        assert len(pwned_range.requests) == 1

        request: Request = pwned_range.requests[0]
        sent: str = str(request.url) + str(dict(request.headers)) + request.content.decode()

        assert request.method == "GET"
        assert str(request.url) == f"https://api.pwnedpasswords.com/range/{digest[:5]}"
        assert digest[5:] not in sent.upper()
        assert STRONG_PASSWORD not in sent

    def test_headers(self, pwned: PwnedPasswordsClient, pwned_range: PwnedRange) -> None:
        """
        The request asks for padding and names the app, with no personal data.

        Args:
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
        """
        pwned.is_breached(STRONG_PASSWORD)

        request: Request = pwned_range.requests[0]

        assert request.headers["Add-Padding"] == "true"
        assert request.headers["User-Agent"] == default_user_agent()

    def test_default_user_agent(self) -> None:
        """
        The default User-Agent is derived from the installed distribution: its name and
        version, no URL (a project made from the template never sends this repository's), no
        personal data.
        """
        user_agent: str = default_user_agent()

        assert user_agent == (
            f"dummy-user-manager/{version('dummy-user-manager')} (breached password check)"
        )
        assert "http" not in user_agent
        assert "github" not in user_agent
        assert "@" not in user_agent

    def test_custom_user_agent(self, pwned_range: PwnedRange) -> None:
        """
        A User-Agent passed to the client replaces the default one.

        Args:
            pwned_range (PwnedRange): The fake range API.
        """
        client: PwnedPasswordsClient = PwnedPasswordsClient(
            MockTransport(pwned_range), user_agent="my-api/1.0 (+https://example.com)"
        )

        try:
            client.is_breached(STRONG_PASSWORD)
        finally:
            client.close()

        assert pwned_range.requests[0].headers["User-Agent"] == "my-api/1.0 (+https://example.com)"
        assert pwned_range.requests[0].headers["Add-Padding"] == "true"

    def test_breached(self, pwned: PwnedPasswordsClient) -> None:
        """
        A password whose suffix comes back with a count is breached.

        Args:
            pwned (PwnedPasswordsClient): The client on the fake range API.
        """
        assert pwned.is_breached(BREACHED_PASSWORD) is True

    def test_not_breached(self, pwned: PwnedPasswordsClient) -> None:
        """
        A password whose suffix does not come back is not breached.

        Args:
            pwned (PwnedPasswordsClient): The client on the fake range API.
        """
        assert pwned.is_breached(STRONG_PASSWORD) is False

    def test_padding_entry_is_not_a_breach(
        self, pwned: PwnedPasswordsClient, pwned_range: PwnedRange
    ) -> None:
        """
        A suffix that comes back with a count of 0 is padding, not a breach.

        Args:
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
        """
        pwned_range.padded.add(STRONG_PASSWORD)

        assert pwned.is_breached(STRONG_PASSWORD) is False

    @mark.parametrize(
        ("failure", "reason"),
        [
            (ConnectTimeout("timed out"), "ConnectTimeout"),
            (ReadError("connection reset"), "ReadError"),
            (503, "HTTP 503"),
            (429, "HTTP 429"),
        ],
    )
    def test_failure_is_unavailable(
        self,
        pwned: PwnedPasswordsClient,
        pwned_range: PwnedRange,
        failure: Exception | int,
        reason: str,
    ) -> None:
        """
        A network error, a timeout or a status other than 200 raises BreachCheckUnavailableError
        with a reason that does not carry the prefix.

        Args:
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
            failure (Exception | int): What the fake does instead of answering.
            reason (str): The expected reason.
        """
        pwned_range.failure = failure

        with raises(BreachCheckUnavailableError) as caught:
            pwned.is_breached(STRONG_PASSWORD)

        assert caught.value.reason == reason
        assert sha1_hex(STRONG_PASSWORD)[:5] not in str(caught.value)


class TestServiceModes:
    """
    Tests for the BREACHED_PASSWORD_CHECK modes in UserService.
    """

    def test_enforce_refuses_breached_create(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
    ) -> None:
        """
        In enforce mode, a breached password is refused and no user is stored.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
        """
        service: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.ENFORCE
        )

        with raises(BreachedPasswordError):
            service.create_user(new_user(BREACHED_PASSWORD))

        assert service.list_users().total == 0

    def test_enforce_accepts_strong_password(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
    ) -> None:
        """
        In enforce mode, a password that is not breached is accepted.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
        """
        service: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.ENFORCE
        )

        assert service.create_user(new_user(STRONG_PASSWORD)).email == "caio@example.com"

    def test_warn_allows_breached_with_warning(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
        logs: list[str],
    ) -> None:
        """
        In warn mode, a breached password is accepted and a warning is logged.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
            logs (list[str]): The captured log lines.
        """
        service: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.WARN
        )

        service.create_user(new_user(BREACHED_PASSWORD))

        assert service.list_users().total == 1
        assert any("WARNING" in line and "Breached password allowed" in line for line in logs)

    def test_off_never_calls_the_api(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
        pwned_range: PwnedRange,
    ) -> None:
        """
        In off mode, a breached password is accepted and nothing is sent.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
        """
        service: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.OFF
        )

        service.create_user(new_user(BREACHED_PASSWORD))

        assert service.list_users().total == 1
        assert pwned_range.requests == []

    @mark.parametrize("failure", [ConnectTimeout("timed out"), ReadError("reset"), 500])
    def test_fail_open(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
        pwned_range: PwnedRange,
        logs: list[str],
        failure: Exception | int,
    ) -> None:
        """
        When the API fails, even a breached password is accepted, with a warning.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
            logs (list[str]): The captured log lines.
            failure (Exception | int): What the fake does instead of answering.
        """
        pwned_range.failure = failure
        service: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.ENFORCE
        )

        service.create_user(new_user(BREACHED_PASSWORD))

        assert service.list_users().total == 1
        assert any("WARNING" in line and "check skipped" in line for line in logs)

    def test_logs_never_carry_the_password_or_hash(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
        pwned_range: PwnedRange,
        logs: list[str],
    ) -> None:
        """
        Neither the password, its SHA-1 nor the prefix sent reach the log, whatever the outcome.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
            logs (list[str]): The captured log lines.
        """
        for mode in (BreachCheckMode.WARN, BreachCheckMode.ENFORCE):
            service: UserService = checked_service(repository, token_repository, pwned, mode)

            try:
                service.create_user(new_user(BREACHED_PASSWORD))
            except BreachedPasswordError:
                pass

        pwned_range.failure = ConnectTimeout("timed out")
        checked_service(repository, token_repository, pwned, BreachCheckMode.ENFORCE).create_user(
            UserCreate(name="Dora Lima", email="dora@example.com", password=BREACHED_PASSWORD)
        )

        text: str = "\n".join(logs)

        assert logs
        assert BREACHED_PASSWORD not in text
        # Uppercase, as sent; the UUIDs in the log are lowercase, so they cannot match by chance.
        assert sha1_hex(BREACHED_PASSWORD)[:5] not in text

    def test_admin_update_with_breached_password(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
        user: UserResponse,
    ) -> None:
        """
        An admin update that sets a breached password is refused; one without a password is
        not checked.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
            user (UserResponse): An active user with the user role.
        """
        service: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.ENFORCE
        )

        with raises(BreachedPasswordError):
            service.update_user(user.id, UserUpdate(password=BREACHED_PASSWORD))

        assert service.update_user(user.id, UserUpdate(name="Bia Lopes")).name == "Bia Lopes"

    def test_wrong_current_password_is_checked_first(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
        pwned_range: PwnedRange,
        user: UserResponse,
    ) -> None:
        """
        A password change with the wrong current password fails before anything is sent.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
            user (UserResponse): An active user with the user role.
        """
        service: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.ENFORCE
        )

        with raises(IncorrectPasswordError):
            service.change_password(
                user.id,
                PasswordChange(current_password="Wrong@1234", new_password=BREACHED_PASSWORD),
            )

        assert pwned_range.requests == []

    def test_login_never_checks(
        self,
        repository: UserRepository,
        token_repository: RefreshTokenRepository,
        pwned: PwnedPasswordsClient,
        pwned_range: PwnedRange,
        service: UserService,
    ) -> None:
        """
        A user whose stored password is breached still logs in, and login sends nothing.

        Args:
            repository (UserRepository): User repository fixture.
            token_repository (RefreshTokenRepository): Token repository fixture.
            pwned (PwnedPasswordsClient): The client on the fake range API.
            pwned_range (PwnedRange): The fake range API.
            service (UserService): A service with the check off, to store the password.
        """
        service.create_user(new_user(BREACHED_PASSWORD))

        enforcing: UserService = checked_service(
            repository, token_repository, pwned, BreachCheckMode.ENFORCE
        )

        assert (
            enforcing.login("caio@example.com", BREACHED_PASSWORD, same).email == "caio@example.com"
        )
        assert pwned_range.requests == []


class TestConfig:
    """
    Tests for reading BREACHED_PASSWORD_CHECK.
    """

    def test_default_is_enforce(self, monkeypatch: MonkeyPatch) -> None:
        """
        Without the variable, the check is enforced.

        Args:
            monkeypatch (MonkeyPatch): pytest's monkeypatch fixture.
        """
        monkeypatch.delenv("BREACHED_PASSWORD_CHECK", raising=False)

        assert load_breach_check_mode() == BreachCheckMode.ENFORCE

    @mark.parametrize(
        ("raw", "mode"),
        [
            ("off", BreachCheckMode.OFF),
            ("WARN", BreachCheckMode.WARN),
            (" enforce ", BreachCheckMode.ENFORCE),
        ],
    )
    def test_values(self, monkeypatch: MonkeyPatch, raw: str, mode: BreachCheckMode) -> None:
        """
        The value is read case-insensitively, surrounding spaces ignored.

        Args:
            monkeypatch (MonkeyPatch): pytest's monkeypatch fixture.
            raw (str): The variable's value.
            mode (BreachCheckMode): The expected mode.
        """
        monkeypatch.setenv("BREACHED_PASSWORD_CHECK", raw)

        assert load_breach_check_mode() == mode

    @mark.parametrize("mode", list(BreachCheckMode))
    def test_the_routes_get_it(self, monkeypatch: MonkeyPatch, mode: BreachCheckMode) -> None:
        """
        The service of each request gets the mode the operator chose. The other tests put one in its
        place, so without this one a check that is always off would go unnoticed.

        Args:
            monkeypatch (MonkeyPatch): pytest's monkeypatch fixture.
            mode (BreachCheckMode): The mode.
        """
        monkeypatch.setenv("BREACHED_PASSWORD_CHECK", mode.value)
        get_breach_check_mode.cache_clear()

        try:
            assert get_breach_check_mode() == mode
        finally:
            get_breach_check_mode.cache_clear()

    def test_unknown_value(self, monkeypatch: MonkeyPatch) -> None:
        """
        An unknown value is a configuration error, so the app does not start.

        Args:
            monkeypatch (MonkeyPatch): pytest's monkeypatch fixture.
        """
        monkeypatch.setenv("BREACHED_PASSWORD_CHECK", "strict")

        with raises(ConfigurationError, match="BREACHED_PASSWORD_CHECK"):
            load_breach_check_mode()


class TestRoutes:
    """
    Tests for the 422 on the three routes that set a password, and for login.
    """

    def test_create_breached(self, client: TestClient, admin: UserResponse) -> None:
        """
        POST /users with a breached password gets 422 with a clear message.

        Args:
            client (TestClient): Test client fixture, with the check enforced.
            admin (UserResponse): An active admin.
        """
        response: Response = client.post(
            "/users",
            json={"name": "Caio Lima", "email": "caio@example.com", "password": BREACHED_PASSWORD},
            headers=bearer(client, "admin@example.com", ADMIN_PASSWORD),
        )

        assert response.status_code == 422
        assert "data breach" in response.json()["detail"]

    def test_create_strong(self, client: TestClient, admin: UserResponse) -> None:
        """
        POST /users with a password that is not breached gets 201.

        Args:
            client (TestClient): Test client fixture, with the check enforced.
            admin (UserResponse): An active admin.
        """
        response: Response = client.post(
            "/users",
            json={"name": "Caio Lima", "email": "caio@example.com", "password": STRONG_PASSWORD},
            headers=bearer(client, "admin@example.com", ADMIN_PASSWORD),
        )

        assert response.status_code == 201

    def test_admin_update_breached(
        self, client: TestClient, admin: UserResponse, user: UserResponse
    ) -> None:
        """
        PUT /users/{id} with a breached password gets 422 and the old password still works.

        Args:
            client (TestClient): Test client fixture, with the check enforced.
            admin (UserResponse): An active admin.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.put(
            f"/users/{user.id}",
            json={"password": BREACHED_PASSWORD},
            headers=bearer(client, "admin@example.com", ADMIN_PASSWORD),
        )

        assert response.status_code == 422
        assert "data breach" in response.json()["detail"]
        assert (
            client.post(
                "/auth/token", data={"username": "bia@example.com", "password": USER_PASSWORD}
            ).status_code
            == 200
        )

    def test_change_own_password_breached(self, client: TestClient, user: UserResponse) -> None:
        """
        PUT /users/me/password with a breached new password gets 422 and the refresh token
        stays valid.

        Args:
            client (TestClient): Test client fixture, with the check enforced.
            user (UserResponse): An active user with the user role.
        """
        tokens: dict[str, Any] = client.post(
            "/auth/token", data={"username": "bia@example.com", "password": USER_PASSWORD}
        ).json()

        response: Response = client.put(
            "/users/me/password",
            json={"current_password": USER_PASSWORD, "new_password": BREACHED_PASSWORD},
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )

        assert response.status_code == 422
        assert "data breach" in response.json()["detail"]
        assert (
            client.post(
                "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
            ).status_code
            == 200
        )

    def test_login_is_unaffected(
        self, client: TestClient, service: UserService, pwned_range: PwnedRange
    ) -> None:
        """
        A user with a breached stored password logs in, and login sends nothing.

        Args:
            client (TestClient): Test client fixture, with the check enforced.
            service (UserService): A service with the check off, to store the password.
            pwned_range (PwnedRange): The fake range API.
        """
        service.create_user(new_user(BREACHED_PASSWORD))

        response: Response = client.post(
            "/auth/token", data={"username": "caio@example.com", "password": BREACHED_PASSWORD}
        )

        assert response.status_code == 200
        assert pwned_range.requests == []
