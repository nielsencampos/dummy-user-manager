"""
API Tests

HTTP tests with FastAPI's TestClient on an in-memory database: the OAuth2 login, refresh and
logout routes, bearer token checks, role permissions on every /users route, and attempts at
access the caller should not have.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any, Final

from fastapi.testclient import TestClient
from httpx2 import Response
from jwt import encode
from pytest import mark

from dummy_user_manager.repositories import RefreshTokenRepository
from dummy_user_manager.schemas import UserResponse
from dummy_user_manager.services import TokenService, UserService, utc_now

from .conftest import ADMIN_PASSWORD, TEST_SETTINGS, USER_PASSWORD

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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
            user (UserResponse): An active user with the user role.
        """
        wrong: Response = login(client, "bia@example.com", "Wrong@1234")
        unknown: Response = login(client, "nobody@example.com", "Wrong@1234")

        assert wrong.status_code == unknown.status_code == 401
        assert wrong.json() == unknown.json()
        assert wrong.headers["WWW-Authenticate"] == "Bearer"

    def test_lockout(self, client: TestClient, user: UserResponse) -> None:
        """
        After 5 wrong passwords the user is blocked, and the right password gets 403.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
            user (UserResponse): An active user with the user role.
        """
        statuses: list[int] = [
            login(client, "bia@example.com", "Wrong@1234").status_code for _ in range(5)
        ]

        assert statuses == [401, 401, 401, 401, 403]
        assert login(client, "bia@example.com", USER_PASSWORD).status_code == 403

    def test_json_body_is_rejected(self, client: TestClient, user: UserResponse) -> None:
        """
        The login takes the OAuth2 form, not JSON.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
            user (UserResponse): An active user with the user role.
        """
        refresh_token: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]

        logout: Response = client.post("/auth/logout", json={"refresh_token": refresh_token})
        after: Response = client.post("/auth/refresh", json={"refresh_token": refresh_token})

        assert logout.status_code == 204
        assert after.status_code == 401

    def test_garbage_refresh_token(self, client: TestClient) -> None:
        """
        A refresh token that was never issued gets 401.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
        """
        response: Response = client.post("/auth/refresh", json={"refresh_token": "garbage"})

        assert response.status_code == 401

    def test_refresh_for_inactivated_user(
        self, client: TestClient, admin: UserResponse, user: UserResponse
    ) -> None:
        """
        Once an admin inactivates a user, the user's refresh token no longer works.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
            admin (UserResponse): An active admin.
            user (UserResponse): An active user with the user role.
        """
        refresh_token: str = login(client, "bia@example.com", USER_PASSWORD).json()["refresh_token"]
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        client.patch(f"/users/{user.id}/inactivate", headers=headers)

        assert (
            client.post("/auth/refresh", json={"refresh_token": refresh_token}).status_code == 401
        )


class TestBearerToken:
    """
    Tests for the access token checks on protected routes.
    """

    def test_no_token(self, client: TestClient) -> None:
        """
        A protected route without a token gets 401 with a Bearer challenge.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
        """
        response: Response = client.get("/users/me")

        assert response.status_code == 401
        assert response.headers["WWW-Authenticate"] == "Bearer"

    def test_malformed_token(self, client: TestClient) -> None:
        """
        A token that is not a JWT gets 401.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
            user (UserResponse): An active user with the user role.
            token_repository (RefreshTokenRepository): In-memory refresh token repository fixture.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
            service (UserService): In-memory user service fixture.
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
            client (TestClient): Test client fixture on the in-memory database.
            service (UserService): In-memory user service fixture.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
            admin (UserResponse): An active admin.
        """
        headers: dict[str, str] = bearer(client, "admin@example.com", ADMIN_PASSWORD)

        response: Response = client.post(
            "/users", json={**NEW_USER, "role": "root"}, headers=headers
        )

        assert response.status_code == 422

    def test_last_admin_cannot_remove_themselves(
        self, client: TestClient, admin: UserResponse
    ) -> None:
        """
        The only admin cannot inactivate, delete or demote themselves (409).

        Args:
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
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

    def test_change_password_wrong_current(self, client: TestClient, user: UserResponse) -> None:
        """
        A wrong current password gets 400.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
            user (UserResponse): An active user with the user role.
        """
        response: Response = client.put(
            "/users/me/password",
            json={"current_password": "Wrong@1234", "new_password": "Novo@12345"},
            headers=bearer(client, "bia@example.com", USER_PASSWORD),
        )

        assert response.status_code == 400

    def test_change_password_weak_new(self, client: TestClient, user: UserResponse) -> None:
        """
        A new password that breaks the rules gets 422.

        Args:
            client (TestClient): Test client fixture on the in-memory database.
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
            client (TestClient): Test client fixture on the in-memory database.
        """
        response: Response = client.get("/health")

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
