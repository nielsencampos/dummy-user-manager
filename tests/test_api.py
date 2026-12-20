"""
API Tests

HTTP tests with FastAPI's TestClient on the test PostgreSQL: the OAuth2 login, refresh and
logout routes, bearer token checks, role permissions on every /users route, and attempts at
access the caller should not have.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Final
from uuid import UUID

from bcrypt import gensalt, hashpw
from fastapi.testclient import TestClient
from httpx2 import Response
from jwt import encode
from loguru import logger
from pytest import mark

from dummy_user_manager.db import Connection
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import UserCreate, UserResponse
from dummy_user_manager.services import TokenService, UserService, utc_now

from .conftest import ADMIN_PASSWORD, TEST_SETTINGS, USER_PASSWORD

# A well-formed id that no user has.
UNKNOWN_ID: Final[str] = "00000000-0000-4000-8000-000000000000"
ADMIN_ROUTES: Final[list[tuple[str, str]]] = [
    ("GET", "/users"),
    ("POST", "/users"),
    ("GET", "/users/{id}"),
    ("PUT", "/users/{id}"),
    ("PATCH", "/users/{id}/inactivate"),
    ("PATCH", "/users/{id}/reactivate"),
    ("PATCH", "/users/{id}/unblock"),
    ("DELETE", "/users/{id}"),
]
NEW_USER: Final[dict[str, str]] = {
    "name": "Caio Lima",
    "email": "caio@example.com",
    "password": "Caio@1234",
}


def login(client: TestClient, email: str, password: str) -> Response:
    """
    Post the OAuth2 password form to /auth/token.

    Args:
        client (TestClient): The test client.
        email (str): Sent as the form's `username`.
        password (str): The password.

    Returns:
        Response: The HTTP response.
    """
    return client.post("/auth/token", data={"username": email, "password": password})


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
    token: str = login(client, email, password).json()["access_token"]

    return {"Authorization": f"Bearer {token}"}


def call(client: TestClient, method: str, path: str, headers: dict[str, str]) -> Response:
    """
    Call a route with a body that is valid for it, so only permissions decide the answer.

    Args:
        client (TestClient): The test client.
        method (str): The HTTP method.
        path (str): The path, with any id filled in.
        headers (dict[str, str]): The request headers.

    Returns:
        Response: The HTTP response.
    """
    body: dict[str, Any] | None = NEW_USER if method in {"POST", "PUT"} else None

    return client.request(method, path, json=body, headers=headers)


class TestLogin:
    """
    Tests for POST /auth/token.
    """

    def test_success(self, client: TestClient, user: UserResponse) -> None:
        """
        Valid credentials return a bearer token pair.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = login(client, "bia@example.com", USER_PASSWORD)
        body: dict[str, Any] = response.json()

        assert response.status_code == 200
        assert body["token_type"] == "bearer"
        assert body["expires_in"] == TEST_SETTINGS.access_token_minutes * 60
        assert body["access_token"] and body["refresh_token"]

    def test_wrong_password_and_unknown_email_look_the_same(
        self, client: TestClient, user: UserResponse
    ) -> None:
        """
        A wrong password and an unknown email give the same 401, so emails cannot be guessed.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        wrong: Response = login(client, "bia@example.com", "Wrong@1234")
        unknown: Response = login(client, "nobody@example.com", "Wrong@1234")

        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json() == unknown.json()
        assert wrong.headers["WWW-Authenticate"] == "Bearer"

    def test_lockout(self, client: TestClient, user: UserResponse) -> None:
        """
        After 5 wrong passwords the user is blocked (each attempt gets 401), and only the right
        password then gets 403.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        statuses: list[int] = [
            login(client, "bia@example.com", "Wrong@1234").status_code for _ in range(5)
        ]

        assert statuses == [401, 401, 401, 401, 401]

        blocked: Response = login(client, "bia@example.com", USER_PASSWORD)

        assert blocked.status_code == 403
        assert blocked.json() == {"detail": "User is blocked."}
        assert user.id not in blocked.text

    def test_blocked_and_inactive_look_unknown_with_a_wrong_password(
        self, client: TestClient, admin: UserResponse, user: UserResponse, service: UserService
    ) -> None:
        """
        With a wrong password, a blocked and an inactive user get the same 401 as an unknown email;
        the 403 needs the right password.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin, so another one can be inactivated.
            user (UserResponse): An active user with the user role, blocked here.
            service (UserService): User service fixture.
        """
        inactive: UserResponse = service.create_user(
            UserCreate(name="Caio Lima", email="caio@example.com", password="Caio@1234")
        )
        service.inactivate_user(inactive.id)
        service.repository.block(user.id)

        unknown: Response = login(client, "nobody@example.com", "Wrong@1234")

        for email, password, detail in (
            ("bia@example.com", USER_PASSWORD, "User is blocked."),
            ("caio@example.com", "Caio@1234", "User is inactive."),
        ):
            wrong: Response = login(client, email, "Wrong@1234")
            right: Response = login(client, email, password)

            assert wrong.status_code == unknown.status_code == 401
            assert wrong.json() == unknown.json()
            assert right.status_code == 403
            assert right.json() == {"detail": detail}

    def test_nul_in_the_email_is_an_unknown_email(self, client: TestClient) -> None:
        """
        An email with a NUL character, which PostgreSQL refuses in a text, gets the same 401 as
        any unknown email, not a 500.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        response: Response = login(client, "bia\x00@example.com", USER_PASSWORD)

        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid credentials."}

    def test_overlong_password_is_a_wrong_password(
        self, client: TestClient, user: UserResponse
    ) -> None:
        """
        A password longer than bcrypt's 72 bytes gets the same 401 for a real and an unknown email.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        known: Response = login(client, "bia@example.com", "A" * 100)
        unknown: Response = login(client, "nobody@example.com", "A" * 100)

        assert known.status_code == unknown.status_code == 401
        assert known.json() == unknown.json()

    def test_failed_login_username_cannot_forge_log_lines(self, client: TestClient) -> None:
        """
        A line break in the username is escaped in the log, so it cannot start a fake log line.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        messages: list[str] = []
        sink_id: int = logger.add(lambda message: messages.append(str(message)), level="WARNING")

        try:
            login(client, "x@example.com\nINFO fake line", "Wrong@1234")
        finally:
            logger.remove(sink_id)

        failed: list[str] = [line for line in messages if "Failed login attempt" in line]

        assert len(failed) == 1
        assert "\\nINFO fake line" in failed[0]
        assert failed[0].count("\n") == 1  # only loguru's own line ending

    def test_token_header_cannot_forge_log_lines(self, client: TestClient) -> None:
        """
        Anybody can write the header of a JWT, and the library quotes it in its errors: none of it
        reaches the log.

        Args:
            client (TestClient): The test client.
        """
        header: dict[str, Any] = {"alg": "HS256", "crit": ["x\nFORGED LINE", "x" * 5000]}
        token: str = encode({"sub": "x"}, "any-key-that-is-long-enough-for-hs256-x", headers=header)
        messages: list[str] = []
        sink: int = logger.add(messages.append, format="{message}")

        try:
            response: Response = client.get(
                "/users/me", headers={"Authorization": f"Bearer {token}"}
            )
        finally:
            logger.remove(sink)

        assert response.status_code == 401
        assert messages == [
            "Rejected bearer token — reason='undecodable access token (InvalidTokenError)'.\n"
        ]

    def test_id_of_the_path_cannot_forge_log_lines(
        self, client: TestClient, admin: UserResponse, user: UserResponse, db: Connection
    ) -> None:
        """
        An ID is escaped and cut in the log, whether it belongs to nobody or is an odd spelling of
        a real one: UUID() takes a line break in place of a leading zero. The answers show it as it
        was sent.
        """
        admin_id: UUID = UUID("0a11ce00-0000-4000-8000-00000000ad01")
        user_id: UUID = UUID("0c0ffee0-0000-4000-8000-00000000be02")

        db.execute("UPDATE users SET id = %s WHERE id = %s", [admin_id, UUID(admin.id)])
        db.execute("UPDATE users SET id = %s WHERE id = %s", [user_id, UUID(user.id)])

        token: str = login(client, admin.email, ADMIN_PASSWORD).json()["access_token"]
        headers: dict[str, str] = {"Authorization": f"Bearer {token}"}
        fake: str = "x%0AFORGED%20LINE"
        me: str = f"%0A{admin_id.hex[1:]}"
        them: str = f"%0A{user_id.hex[1:]}"
        long: str = "urn:" * 500
        requests: list[tuple[str, str, int]] = [
            ("GET", f"/users/{fake}", 404),
            ("PUT", f"/users/{fake}", 404),
            ("DELETE", f"/users/{fake}", 404),
            ("POST", f"/users/{fake}/invite", 404),
            ("DELETE", f"/users/me/tokens/{fake}", 404),
            ("GET", f"/users/{'x' * 2000}", 404),
            *(
                ("PATCH", f"/users/{fake}/{do}", 404)
                for do in ("inactivate", "reactivate", "unblock")
            ),
            ("POST", f"/users/{me}/invite", 409),
            ("POST", f"/users/{long}{me}/invite", 409),
            ("PATCH", f"/users/{me}/inactivate", 409),
            ("DELETE", f"/users/{long}{me}", 409),
            ("GET", f"/users/{them}", 200),
            ("PUT", f"/users/{them}", 200),
            *(
                ("PATCH", f"/users/{them}/{do}", 200)
                for do in ("inactivate", "reactivate", "unblock")
            ),
            ("DELETE", f"/users/{long}{them}", 204),
        ]
        messages: list[str] = []
        sink_id: int = logger.add(messages.append, level="DEBUG", format="{message}")

        try:
            for method, path, status_code in requests:
                before: int = len(messages)
                body: dict[str, str] | None = {"name": "Bia Lima"} if method == "PUT" else None
                response: Response = client.request(method, path, json=body, headers=headers)

                assert response.status_code == status_code, path[:60]
                assert len(messages) > before

                if fake in path:
                    assert "x\nFORGED LINE" in response.json()["detail"]
        finally:
            logger.remove(sink_id)

        for message in messages:
            assert message.count("\n") == 1, message  # only loguru's own line ending
            assert len(message) < 600

        assert sum("id='x\\nFORGED LINE'" in message for message in messages) == 7

    def test_odd_spellings_of_personal_ids_are_logged_as_the_id(
        self, client: TestClient, admin: UserResponse, db: Connection
    ) -> None:
        """
        The log of a revoked token and of a new invite has the ID itself, however it was sent.
        """
        token: str = login(client, admin.email, ADMIN_PASSWORD).json()["access_token"]
        headers: dict[str, str] = {"Authorization": f"Bearer {token}"}
        new_id: UUID = UUID("0c0ffee0-0000-4000-8000-00000000be03")
        spelling: str = f"%0A{new_id.hex[1:]}"

        client.post("/users/me/tokens", json={"name": "CI"}, headers=headers)
        client.post("/users", json={"name": "Pia Nunes", "email": "pia@b.com"}, headers=headers)
        db.execute("UPDATE personal_access_tokens SET id = %s", [new_id])
        db.execute("UPDATE users SET id = %s WHERE email = 'pia@b.com'", [new_id])

        messages: list[str] = []
        sink_id: int = logger.add(messages.append, level="INFO", format="{message}")

        try:
            assert client.delete(f"/users/me/tokens/{spelling}", headers=headers).is_success
            assert client.post(f"/users/{spelling}/invite", headers=headers).is_success
        finally:
            logger.remove(sink_id)

        assert messages == [
            f"Personal token revoked — id='{admin.id}', token_id='{new_id}'.\n",
            f"Invite created — id='{new_id}'.\n",
        ]

    def test_json_body_is_rejected(self, client: TestClient, user: UserResponse) -> None:
        """
        The login takes the OAuth2 form, not JSON.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.post(
            "/auth/token", json={"username": "bia@example.com", "password": USER_PASSWORD}
        )

        assert response.status_code == 422

    def test_old_login_route_is_gone(self, client: TestClient, user: UserResponse) -> None:
        """
        The v1 POST /login route no longer exists.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.post(
            "/login", json={"email": "bia@example.com", "password": USER_PASSWORD}
        )

        assert response.status_code == 404


class TestRefreshAndLogout:
    """
    Tests for POST /auth/refresh and POST /auth/logout.
    """

    def test_refresh_rotates(self, client: TestClient, user: UserResponse) -> None:
        """
        A refresh token gives a new pair once; using it again gets 401.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        refresh_token: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]

        first: Response = client.post("/auth/refresh", json={"refresh_token": refresh_token})
        second: Response = client.post("/auth/refresh", json={"refresh_token": refresh_token})

        assert first.status_code == 200
        assert first.json()["refresh_token"] != refresh_token
        assert second.status_code == 401

    def test_reuse_kills_the_rotated_token_too(
        self, client: TestClient, user: UserResponse
    ) -> None:
        """
        After a stolen token is reused, the token rotated from it stops working too.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        stolen: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]
        rotated: str = client.post("/auth/refresh", json={"refresh_token": stolen}).json()[
            "refresh_token"
        ]

        client.post("/auth/refresh", json={"refresh_token": stolen})

        assert client.post("/auth/refresh", json={"refresh_token": rotated}).status_code == 401

    def test_logout(self, client: TestClient, user: UserResponse) -> None:
        """
        Logout answers 204 and the refresh token stops working.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        refresh_token: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]

        logout: Response = client.post("/auth/logout", json={"refresh_token": refresh_token})
        after: Response = client.post("/auth/refresh", json={"refresh_token": refresh_token})

        assert logout.status_code == 204
        assert after.status_code == 401

    def test_logout_with_an_exchanged_token(self, client: TestClient, user: UserResponse) -> None:
        """
        A logout with a token that a refresh already exchanged still answers 204, and ends the
        token that the refresh gave: it was a reuse.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        stolen: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]
        rotated: str = client.post("/auth/refresh", json={"refresh_token": stolen}).json()[
            "refresh_token"
        ]

        logout: Response = client.post("/auth/logout", json={"refresh_token": stolen})
        after: Response = client.post("/auth/refresh", json={"refresh_token": rotated})

        assert logout.status_code == 204
        assert after.status_code == 401

    def test_garbage_refresh_token(self, client: TestClient) -> None:
        """
        A refresh token that was never issued gets 401.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        response: Response = client.post("/auth/refresh", json={"refresh_token": "garbage"})

        assert response.status_code == 401

    @mark.parametrize("value", [r'"\ud800"', "NaN"])
    def test_input_that_json_cannot_carry_back(self, client: TestClient, value: str) -> None:
        """
        A rejected value that cannot be quoted in a JSON answer (a lone surrogate, a NaN) still
        gets a 422 that says what is wrong, not a 500.

        Args:
            client (TestClient): Test client fixture on the test database.
            value (str): The raw JSON value of `refresh_token`.
        """
        response: Response = client.post(
            "/auth/refresh",
            content=f'{{"refresh_token": {value}}}',
            headers={"Content-Type": "application/json"},
        )

        assert response.status_code == 422

        error: dict[str, Any] = response.json()["detail"][0]

        assert error["loc"] == ["body", "refresh_token"]
        assert set(error) == {"type", "loc", "msg"}

    def test_overlong_refresh_token_is_rejected(self, client: TestClient) -> None:
        """
        A refresh token longer than an issued one (64 characters) is refused before any lookup.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        body: dict[str, str] = {"refresh_token": "a" * 65}

        assert client.post("/auth/refresh", json=body).status_code == 422
        assert client.post("/auth/logout", json=body).status_code == 422

    def test_refresh_for_inactivated_user(
        self, client: TestClient, admin: UserResponse, user: UserResponse
    ) -> None:
        """
        Once an admin inactivates a user, the user's refresh token no longer works.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
            user (UserResponse): An active user with the user role.
        """
        refresh_token: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        client.patch(f"/users/{user.id}/inactivate", headers=headers)

        assert (
            client.post("/auth/refresh", json={"refresh_token": refresh_token}).status_code == 401
        )

    def test_refresh_for_blocked_user(
        self, client: TestClient, user: UserResponse, service: UserService
    ) -> None:
        """
        A lockout does not revoke the refresh tokens, but refreshing answers 403 and spends the
        token: after an unblock, the user logs in again.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
            service (UserService): User service fixture.
        """
        body: dict[str, str] = {
            "refresh_token": login(client, user.email, USER_PASSWORD).json()["refresh_token"]
        }

        service.repository.block(user.id)

        response: Response = client.post("/auth/refresh", json=body)

        assert response.status_code == 403
        assert response.json() == {"detail": "User is blocked."}

        service.unblock_user(user.id)

        assert client.post("/auth/refresh", json=body).status_code == 401


class TestBearerToken:
    """
    Tests for the access token checks on protected routes.
    """

    def test_no_token(self, client: TestClient) -> None:
        """
        A protected route without a token gets 401 with a Bearer challenge.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        response: Response = client.get("/users/me")

        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"

    def test_malformed_token(self, client: TestClient) -> None:
        """
        A token that is not a JWT gets 401.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        response: Response = client.get(
            "/users/me", headers={"Authorization": "Bearer not-a-token"}
        )

        assert response.status_code == 401

    def test_expired_token(
        self, client: TestClient, user: UserResponse, token_repository: RefreshTokenRepository
    ) -> None:
        """
        An access token issued long enough ago gets 401.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
            token_repository (RefreshTokenRepository): Refresh token repository fixture.
        """
        past: TokenService = TokenService(
            TEST_SETTINGS, token_repository, now=lambda: utc_now() - timedelta(hours=1)
        )
        token: str = past.create_access_token(user)

        response: Response = client.get("/users/me", headers={"Authorization": f"Bearer {token}"})

        assert response.status_code == 401

    def test_forged_admin_token(self, client: TestClient, user: UserResponse) -> None:
        """
        A token claiming the admin role but signed with another key gets 401.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        claims: dict[str, Any] = {
            "sub": user.id,
            "role": "admin",
            "type": "access",
            "iat": utc_now(),
            "exp": utc_now() + timedelta(minutes=5),
        }
        token: str = encode(claims, "attacker-key-that-is-long-enough-for-hs256-x", "HS256")

        response: Response = client.get("/users", headers={"Authorization": f"Bearer {token}"})

        assert response.status_code == 401

    def test_refresh_token_used_as_access_token(
        self, client: TestClient, user: UserResponse
    ) -> None:
        """
        A refresh token sent as a bearer token gets 401.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        refresh_token: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]

        response: Response = client.get(
            "/users/me", headers={"Authorization": f"Bearer {refresh_token}"}
        )

        assert response.status_code == 401

    def test_deleted_user_token(
        self, client: TestClient, service: UserService, user: UserResponse
    ) -> None:
        """
        The access token of a deleted user gets 401 right away.

        Args:
            client (TestClient): Test client fixture on the test database.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        headers: dict[str, str] = bearer(client, "bia@example.com", USER_PASSWORD)

        service.delete_user(user.id)

        assert client.get("/users/me", headers=headers).status_code == 401

    def test_inactivated_user_token(
        self, client: TestClient, service: UserService, user: UserResponse
    ) -> None:
        """
        The access token of a user inactivated after login gets 403 right away.

        Args:
            client (TestClient): Test client fixture on the test database.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        headers: dict[str, str] = bearer(client, "bia@example.com", USER_PASSWORD)

        service.inactivate_user(user.id)

        assert client.get("/users/me", headers=headers).status_code == 403


class TestPermissions:
    """
    Tests for what each role may call.
    """

    @mark.parametrize(("method", "path"), ADMIN_ROUTES)
    def test_user_role_gets_403_on_admin_routes(
        self, client: TestClient, user: UserResponse, admin: UserResponse, method: str, path: str
    ) -> None:
        """
        A regular user gets 403 on every admin route, even on their own id.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
            admin (UserResponse): An active admin.
            method (str): The HTTP method of the route.
            path (str): The route's path template.
        """
        headers: dict[str, str] = bearer(client, "bia@example.com", USER_PASSWORD)

        response: Response = call(client, method, path.format(id=user.id), headers)

        assert response.status_code == 403

    @mark.parametrize(("method", "path"), ADMIN_ROUTES)
    def test_anonymous_gets_401_on_admin_routes(
        self, client: TestClient, user: UserResponse, method: str, path: str
    ) -> None:
        """
        Without a token every admin route gets 401, so there is no public sign-up.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
            method (str): The HTTP method of the route.
            path (str): The route's path template.
        """
        response: Response = call(client, method, path.format(id=user.id), {})

        assert response.status_code == 401

    def test_admin_lists_users(
        self, client: TestClient, admin: UserResponse, user: UserResponse
    ) -> None:
        """
        An admin lists every user, with their roles.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
            user (UserResponse): An active user with the user role.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        response: Response = client.get("/users", headers=headers)

        assert response.status_code == 200
        assert {u["role"] for u in response.json()["users"]} == {"admin", "user"}

    def test_admin_creates_admin(self, client: TestClient, admin: UserResponse) -> None:
        """
        An admin can create another admin.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        response: Response = client.post(
            "/users", json={**NEW_USER, "role": "admin"}, headers=headers
        )

        assert response.status_code == 201
        assert response.json()["role"] == "admin"

    def test_invalid_role_is_rejected(self, client: TestClient, admin: UserResponse) -> None:
        """
        A role other than admin or user gets 422.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        response: Response = client.post(
            "/users", json={**NEW_USER, "role": "root"}, headers=headers
        )

        assert response.status_code == 422

    @mark.parametrize(("method", "path"), [route for route in ADMIN_ROUTES if "{id}" in route[1]])
    @mark.parametrize("user_id", [UNKNOWN_ID, "not-a-uuid"])
    def test_unknown_user_is_404(
        self, client: TestClient, admin: UserResponse, method: str, path: str, user_id: str
    ) -> None:
        """
        Every admin route about one user answers 404 for an id nobody has, and for what is not
        an id at all.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
            method (str): The HTTP method of the route.
            path (str): The route's path template.
            user_id (str): The id that matches no user.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        response: Response = call(client, method, path.format(id=user_id), headers)

        assert response.status_code == 404
        assert response.json() == {"detail": f"User with id {user_id} not found."}

    def test_recovery_routes(
        self, client: TestClient, admin: UserResponse, user: UserResponse, service: UserService
    ) -> None:
        """
        An admin inactivates a user and brings them back with reactivate, and brings back a
        blocked one with unblock.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
            user (UserResponse): An active user with the user role.
            service (UserService): User service fixture.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)
        url: str = f"/users/{user.id}"

        assert client.patch(f"{url}/inactivate", headers=headers).json()["is_active"] is False
        assert client.patch(f"{url}/reactivate", headers=headers).json()["is_active"] is True

        service.repository.block(user.id)

        assert client.get(url, headers=headers).json()["is_blocked"] is True
        assert client.patch(f"{url}/unblock", headers=headers).json()["is_blocked"] is False

    def test_duplicated_email_is_409(
        self, client: TestClient, admin: UserResponse, user: UserResponse
    ) -> None:
        """
        An email another user has gets 409, on create and on update.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
            user (UserResponse): An active user with the user role.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        created: Response = client.post(
            "/users", json={**NEW_USER, "email": user.email}, headers=headers
        )
        updated: Response = client.put(
            f"/users/{admin.id}", json={"email": user.email}, headers=headers
        )

        assert (created.status_code, updated.status_code) == (409, 409)

    def test_offset_beyond_the_limit_is_422(self, client: TestClient, admin: UserResponse) -> None:
        """
        An offset PostgreSQL could not hold is refused as invalid, and the largest one allowed
        works.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        assert client.get(f"/users?offset={10**30}", headers=headers).status_code == 422
        assert client.get(f"/users?offset={2**31 - 1}", headers=headers).status_code == 200

    def test_last_admin_cannot_remove_themselves(
        self, client: TestClient, admin: UserResponse
    ) -> None:
        """
        The only admin cannot inactivate, delete or demote themselves (409).

        Args:
            client (TestClient): Test client fixture on the test database.
            admin (UserResponse): An active admin.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        assert client.patch(f"/users/{admin.id}/inactivate", headers=headers).status_code == 409
        assert client.delete(f"/users/{admin.id}", headers=headers).status_code == 409
        assert (
            client.put(f"/users/{admin.id}", json={"role": "user"}, headers=headers).status_code
            == 409
        )


class TestMe:
    """
    Tests for the /users/me routes.
    """

    def test_get_me(self, client: TestClient, user: UserResponse) -> None:
        """
        GET /users/me returns the caller's profile, without the password.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.get(
            "/users/me", headers=bearer(client, "bia@example.com", USER_PASSWORD)
        )

        assert response.status_code == 200
        assert response.json()["id"] == user.id
        assert "password" not in response.json()

    def test_update_me(self, client: TestClient, user: UserResponse) -> None:
        """
        A user changes their own name.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.put(
            "/users/me",
            json={"name": "Bia Lima"},
            headers=bearer(client, "bia@example.com", USER_PASSWORD),
        )

        assert response.status_code == 200
        assert response.json()["name"] == "Bia Lima"

    def test_cannot_escalate_through_me(self, client: TestClient, user: UserResponse) -> None:
        """
        Fields outside the profile (role, is_active, password) are ignored on PUT /users/me.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        headers: dict[str, str] = bearer(client, "bia@example.com", USER_PASSWORD)

        response: Response = client.put(
            "/users/me",
            json={"role": "admin", "is_active": True, "password": "Hack@12345"},
            headers=headers,
        )

        assert response.status_code == 200
        assert response.json()["role"] == "user"
        assert login(client, "bia@example.com", USER_PASSWORD).status_code == 200

    def test_update_me_duplicate_email(
        self, client: TestClient, user: UserResponse, admin: UserResponse
    ) -> None:
        """
        Taking another user's email gets 409.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
            admin (UserResponse): An active admin.
        """
        response: Response = client.put(
            "/users/me",
            json={"email": "admin@example.com"},
            headers=bearer(client, "bia@example.com", USER_PASSWORD),
        )

        assert response.status_code == 409

    def test_change_password(self, client: TestClient, user: UserResponse) -> None:
        """
        A user changes their password: 204, the new one logs in, the old refresh token dies.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        tokens: dict[str, Any] = login(client, "bia@example.com", USER_PASSWORD).json()

        response: Response = client.put(
            "/users/me/password",
            json={"current_password": USER_PASSWORD, "new_password": "Novo@12345"},
            headers={"Authorization": f"Bearer {tokens['access_token']}"},
        )

        assert response.status_code == 204
        assert login(client, "bia@example.com", "Novo@12345").status_code == 200
        assert (
            client.post(
                "/auth/refresh", json={"refresh_token": tokens["refresh_token"]}
            ).status_code
            == 401
        )

    def test_old_password_ending_in_a_line_break(
        self, client: TestClient, repository: UserRepository
    ) -> None:
        """
        A password set before a final line break was refused still logs in, and is accepted as the
        current one to set another.

        Args:
            client (TestClient): Test client fixture on the test database.
            repository (UserRepository): User repository fixture.
        """
        old: str = f"{USER_PASSWORD}\n"
        form: dict[str, str] = {"username": "eva@example.com", "password": old}
        repository.create("Eva Dias", "eva@example.com", hashpw(old.encode(), gensalt(4)).decode())

        login: Response = client.post("/auth/token", data=form)
        change: Response = client.put(
            "/users/me/password",
            json={"current_password": old, "new_password": "Novo@12345"},
            headers={"Authorization": f"Bearer {login.json()['access_token']}"},
        )

        assert login.status_code == 200
        assert change.status_code == 204
        assert client.post("/auth/token", data=form).status_code == 401

    def test_change_password_wrong_current(self, client: TestClient, user: UserResponse) -> None:
        """
        A wrong current password gets 400.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.put(
            "/users/me/password",
            json={"current_password": "Wrong@1234", "new_password": "Novo@12345"},
            headers=bearer(client, "bia@example.com", USER_PASSWORD),
        )

        assert response.status_code == 400

    def test_wrong_current_passwords_lock_out(self, client: TestClient, user: UserResponse) -> None:
        """
        Wrong current passwords count as wrong logins: after 5 the user is blocked, each attempt
        still gets the same 400, and the same token then gets 403, the right password included.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        headers: dict[str, str] = bearer(client, "bia@example.com", USER_PASSWORD)
        wrong: list[Response] = [
            client.put(
                "/users/me/password",
                json={"current_password": "Wrong@1234", "new_password": "Novo@12345"},
                headers=headers,
            )
            for _ in range(5)
        ]

        assert [response.status_code for response in wrong] == [400] * 5
        assert all(
            response.json() == {"detail": "Current password is incorrect."} for response in wrong
        )

        right: Response = client.put(
            "/users/me/password",
            json={"current_password": USER_PASSWORD, "new_password": "Novo@12345"},
            headers=headers,
        )

        assert right.status_code == 403
        assert right.json() == {"detail": "User is blocked."}
        assert login(client, "bia@example.com", USER_PASSWORD).status_code == 403

    def test_current_password_with_a_lone_surrogate(
        self, client: TestClient, user: UserResponse, service: UserService
    ) -> None:
        """
        A current password with half of a character (a lone surrogate) is a 422 of the schema, as
        in the Go API, and not a 500 from bcrypt: it is not counted as a wrong password, and
        neither the answer nor the log quotes it.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
            service (UserService): User service fixture.
        """
        messages: list[str] = []
        sink: int = logger.add(messages.append, level="DEBUG", format="{message}")

        try:
            response: Response = client.put(
                "/users/me/password",
                content='{"current_password": "Hidden@12\\ud800", "new_password": "Novo@12345"}',
                headers={
                    **bearer(client, "bia@example.com", USER_PASSWORD),
                    "Content-Type": "application/json",
                },
            )
        finally:
            logger.remove(sink)

        assert response.status_code == 422
        assert response.json() == {
            "detail": [
                {
                    "type": "string_unicode",
                    "loc": ["body", "current_password"],
                    "msg": "Input should be a valid string, unable to parse raw data as a unicode "
                    "string",
                }
            ]
        }
        assert service.repository.get_by_id(user.id)["failed_login_attempts"] == 0
        assert not any("Hidden" in message for message in messages)

    def test_change_password_weak_new(self, client: TestClient, user: UserResponse) -> None:
        """
        A new password that breaks the rules gets 422.

        Args:
            client (TestClient): Test client fixture on the test database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.put(
            "/users/me/password",
            json={"current_password": USER_PASSWORD, "new_password": "weak"},
            headers=bearer(client, "bia@example.com", USER_PASSWORD),
        )

        assert response.status_code == 422


class TestHealth:
    """
    Tests for the public health check.
    """

    def test_health_is_public(self, client: TestClient) -> None:
        """
        GET /health needs no token.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        response: Response = client.get("/health")

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
