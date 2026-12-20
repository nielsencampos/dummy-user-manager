"""
Personal Token Tests

Personal access tokens: what is stored, who sees and revokes them, the limit, the last use, and
what each scope may do on every route of the app.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any, Final
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from loguru import logger
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.api.dependencies import (
    AdminUser,
    AdminUserOrToken,
    CurrentUser,
    CurrentUserOrToken,
)
from dummy_user_manager.core import (
    InvalidTokenError,
    PersonalTokenLimitError,
    PersonalTokenNotFoundError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
)
from dummy_user_manager.db import Connection, Database
from dummy_user_manager.main import app
from dummy_user_manager.repositories import PersonalTokenRepository, UserRepository
from dummy_user_manager.schemas import (
    PERSONAL_TOKEN_PATTERN,
    PersonalTokenCreate,
    PersonalTokenCreated,
    TokenScope,
    UserResponse,
)
from dummy_user_manager.services import (
    AuthService,
    Identity,
    PersonalTokenService,
    UserService,
)
from dummy_user_manager.services.personal_token_service import MAX_PERSONAL_TOKENS

from .conftest import (
    ADMIN_PASSWORD,
    USER_PASSWORD,
    Clock,
    database_on,
    limit_lock_wait,
    open_connection,
)
from .test_concurrency import Attempt

UNKNOWN_ID: Final[str] = "00000000-0000-4000-8000-000000000000"
UNKNOWN_TOKEN: Final[str] = "dum_pat_" + "x" * 43
TOKENS_PATH: Final[str] = "/users/me/tokens"
NEW_USER: Final[dict[str, str]] = {"name": "Caio Lima", "email": "caio@example.com"}

# Routes that take no bearer token.
PUBLIC: Final[set[str]] = {
    "POST /auth/token",
    "POST /auth/refresh",
    "POST /auth/logout",
    "POST /auth/accept-invite",
    "GET /health",
    "GET /health/ready",
}
# Routes a `read` token may call, the ones that also need `read:write`, and the ones no personal
# token may call. A new route fails the tests until it is in one of these.
READ: Final[set[str]] = {"GET /users/me", "GET /users", "GET /users/{user_id}"}
WRITE: Final[set[str]] = {
    "POST /users",
    "PUT /users/me",
    "PUT /users/{user_id}",
    "PATCH /users/{user_id}/inactivate",
    "PATCH /users/{user_id}/reactivate",
    "PATCH /users/{user_id}/unblock",
    "DELETE /users/{user_id}",
}
LOGIN_ONLY: Final[set[str]] = {
    "PUT /users/me/password",
    "POST /users/{user_id}/invite",
    "GET /users/me/tokens",
    "POST /users/me/tokens",
    "DELETE /users/me/tokens/{token_id}",
}
# A valid body for each route that takes one, so only the token decides the answer.
BODIES: Final[dict[str, dict[str, Any]]] = {
    "PUT /users/me": {"name": "Nova Lima"},
    "PUT /users/{user_id}": {"name": "Nova Lima"},
    "PUT /users/me/password": {"current_password": ADMIN_PASSWORD, "new_password": "Novo@12345"},
    "POST /users": NEW_USER,
    "POST /users/me/tokens": {"name": "Another"},
}


def bearer(token: str) -> dict[str, str]:
    """
    Build the Authorization header.

    Args:
        token (str): The access or personal token.

    Returns:
        dict[str, str]: The header.
    """
    return {"Authorization": f"Bearer {token}"}


def login(client: TestClient, email: str, password: str) -> dict[str, str]:
    """
    Log in through the API.

    Args:
        client (TestClient): The test client.
        email (str): The user's email.
        password (str): The user's password.

    Returns:
        dict[str, str]: The Authorization header with the access token.
    """
    response: Response = client.post("/auth/token", data={"username": email, "password": password})

    return bearer(response.json()["access_token"])


@fixture()
def live(database: Database) -> PersonalTokenService:
    """
    The service on the real clock, as the app's, for tests that go through HTTP.

    Args:
        database (Database): The test Database fixture.

    Returns:
        PersonalTokenService: The service.
    """
    return PersonalTokenService(PersonalTokenRepository(database), UserRepository(database))


def make(
    service: PersonalTokenService,
    owner: UserResponse,
    scope: TokenScope = TokenScope.READ,
    days: int = 90,
) -> PersonalTokenCreated:
    """
    Create a token.

    Args:
        service (PersonalTokenService): The service.
        owner (UserResponse): The owner.
        scope (TokenScope): The scope.
        days (int): The lifetime.

    Returns:
        PersonalTokenCreated: The token.
    """
    return service.create(
        owner.id, PersonalTokenCreate(name="CI", scope=scope, expires_in_days=days)
    )


class TestService:
    """
    Tests for the business rules, on a clock the test moves.
    """

    def test_only_the_hash_is_stored(
        self,
        personal_token_service: PersonalTokenService,
        user: UserResponse,
        db: Connection,
        clock: Clock,
    ) -> None:
        """
        The token has the prefix a scanner looks for, and the table has its SHA-256, never itself.
        """
        created: PersonalTokenCreated = make(personal_token_service, user)
        rows: list[tuple[Any, ...]] = db.execute("SELECT * FROM personal_access_tokens").fetchall()

        assert PERSONAL_TOKEN_PATTERN.fullmatch(created.token)
        assert created.token not in str(rows)
        assert sha256(created.token.encode()).hexdigest() in str(rows)
        assert created.expires_at == clock.current + timedelta(days=90)

    def test_authenticates_its_owner(
        self,
        auth_service: AuthService,
        personal_token_service: PersonalTokenService,
        user: UserResponse,
    ) -> None:
        """
        The token stands for its owner, with its scope; an access token has none.
        """
        created: PersonalTokenCreated = make(personal_token_service, user)
        access: str = auth_service.login(user.email, USER_PASSWORD).access_token

        personal: Identity = auth_service.authenticate(created.token)
        logged_in: Identity = auth_service.authenticate(access)

        assert (personal.user.id, personal.scope) == (user.id, TokenScope.READ)
        assert (logged_in.user.id, logged_in.scope) == (user.id, None)

    @mark.parametrize("state", ["unknown", "expired", "revoked"])
    def test_unusable_token(
        self,
        auth_service: AuthService,
        personal_token_service: PersonalTokenService,
        user: UserResponse,
        clock: Clock,
        state: str,
    ) -> None:
        """
        An unknown, expired or revoked token is invalid, and only the log says which. A token still
        works right before it expires.
        """
        created: PersonalTokenCreated = make(personal_token_service, user, days=1)
        token: str = created.token

        if state == "unknown":
            token = UNKNOWN_TOKEN
        elif state == "expired":
            clock.advance(days=1, seconds=-1)
            auth_service.authenticate(token)
            clock.advance(seconds=1)
        else:
            personal_token_service.revoke(user.id, created.id)

        with raises(InvalidTokenError) as error:
            auth_service.authenticate(token)

        assert str(error.value) == "Invalid or expired token."
        assert error.value.reason == f"{state} personal token"

    def test_owner_is_read_on_every_use(
        self,
        auth_service: AuthService,
        personal_token_service: PersonalTokenService,
        service: UserService,
        admin: UserResponse,
        user: UserResponse,
    ) -> None:
        """
        Blocking and inactivating stop the token at once, reactivating brings it back, a password
        change leaves it alone, and deleting the owner deletes it.
        """
        token: str = make(personal_token_service, user).token

        service.repository.block(user.id)

        with raises(UserBlockedError):
            auth_service.authenticate(token)

        service.reactivate_user(user.id)
        service.inactivate_user(user.id)

        with raises(UserInactiveError):
            auth_service.authenticate(token)

        service.reactivate_user(user.id)
        service.repository.update(user.id, {"password": "another hash", "role": "admin"})

        assert auth_service.authenticate(token).user.role == "admin"

        service.delete_user(user.id)

        with raises(InvalidTokenError):
            auth_service.authenticate(token)

    def test_limit_counts_only_usable_tokens(
        self,
        personal_token_service: PersonalTokenService,
        user: UserResponse,
        admin: UserResponse,
        db: Connection,
        clock: Clock,
    ) -> None:
        """
        One more than the limit is refused. Expired and revoked tokens do not count and are deleted
        by the next creation; another user's tokens are neither counted nor deleted.
        """
        make(personal_token_service, admin, days=1)
        first: PersonalTokenCreated = make(personal_token_service, user, days=2)

        for _ in range(MAX_PERSONAL_TOKENS - 1):
            make(personal_token_service, user)

        with raises(PersonalTokenLimitError):
            make(personal_token_service, user)

        personal_token_service.revoke(user.id, first.id)
        make(personal_token_service, user)

        with raises(PersonalTokenLimitError):
            make(personal_token_service, user)

        clock.advance(days=90)
        make(personal_token_service, user)

        assert len(personal_token_service.list_tokens(user.id).tokens) == 1
        assert len(personal_token_service.list_tokens(admin.id).tokens) == 1
        assert db.execute("SELECT COUNT(1) FROM personal_access_tokens").fetchone() == (2,)

    def test_limit_holds_for_requests_at_once(
        self, database_url: str, db: Connection, user: UserResponse, monkeypatch: MonkeyPatch
    ) -> None:
        """
        A creation waits for another of the same user that has counted the tokens and stored nothing
        yet, then counts its token too. Without the lock on the owner both would pass the limit.
        """
        connection: Connection = open_connection(database_url)
        here, there = (
            PersonalTokenService(
                PersonalTokenRepository(database_on(c)), UserRepository(database_on(c))
            )
            for c in (db, connection)
        )
        others: list[Attempt] = []
        waiting: list[bool] = []
        real_count: Callable[[str], int] = here.repository.count

        for _ in range(MAX_PERSONAL_TOKENS - 1):
            make(here, user)

        def count(user_id: str) -> int:
            """
            Count the tokens, then let the other creation run.

            Args:
                user_id (str): The owner.

            Returns:
                int: The real count.
            """
            stored: int = real_count(user_id)

            others.append(Attempt(lambda: make(there, user)))
            waiting.append(others[0].is_waiting())

            return stored

        monkeypatch.setattr(here.repository, "count", count)

        try:
            make(here, user)
            outcome: str = others[0].finish()
        finally:
            connection.close()

        assert waiting == [True]
        assert outcome == "PersonalTokenLimitError"
        assert len(here.list_tokens(user.id).tokens) == MAX_PERSONAL_TOKENS

    def test_owner_gone(
        self, personal_token_service: PersonalTokenService, user: UserResponse, service: UserService
    ) -> None:
        """
        A user deleted while creating a token gets no token and no database error.
        """
        service.delete_user(user.id)

        with raises(UserNotFoundError):
            make(personal_token_service, user)

    def test_last_use_is_written_now_and_then(
        self,
        auth_service: AuthService,
        personal_token_service: PersonalTokenService,
        user: UserResponse,
        clock: Clock,
    ) -> None:
        """
        The first use is stored, the ones within 5 minutes of it are not, and the next one is. A
        refused use is not a use.
        """

        def last_use() -> datetime | None:
            """
            Read the stored last use.

            Returns:
                datetime | None: The time, or None.
            """
            return personal_token_service.list_tokens(user.id).tokens[0].last_used_at

        token: str = make(personal_token_service, user).token

        auth_service.users.repository.block(user.id)

        with raises(UserBlockedError):
            auth_service.authenticate(token)

        assert last_use() is None

        auth_service.users.reactivate_user(user.id)
        auth_service.authenticate(token)

        first: datetime = clock.current

        assert last_use() == first

        clock.advance(minutes=4, seconds=59)
        auth_service.authenticate(token)

        assert last_use() == first

        clock.advance(seconds=1)
        auth_service.authenticate(token)

        assert last_use() == clock.current

    def test_recent_use_costs_no_write(
        self,
        auth_service: AuthService,
        personal_token_service: PersonalTokenService,
        user: UserResponse,
        db: Connection,
        clock: Clock,
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        Within the interval a request sends no write at all. One that read the value before another
        stored it does send one, and the row is not rewritten.
        """
        created: PersonalTokenCreated = make(personal_token_service, user)

        auth_service.authenticate(created.token)

        query: str = "SELECT last_used_at FROM personal_access_tokens"
        before: tuple[Any, ...] | None = db.execute(query).fetchone()

        with monkeypatch.context() as patch:
            patch.delattr(PersonalTokenRepository, "record_use")
            auth_service.authenticate(created.token)

        clock.advance(seconds=1)
        personal_token_service.record_use({"id": created.id, "last_used_at": None})

        assert db.execute(query).fetchone() == before

    def test_use_does_not_wait_for_the_owner(
        self,
        auth_service: AuthService,
        personal_token_service: PersonalTokenService,
        user: UserResponse,
        database_url: str,
        db: Connection,
    ) -> None:
        """
        A request with a personal token, its write of the last use included, does not need the lock
        on the owner's row: it goes through while another transaction holds it.
        """
        token: str = make(personal_token_service, user).token

        limit_lock_wait(db)

        with open_connection(database_url) as other, other.transaction():
            other.execute("SELECT 1 FROM users WHERE id = %s FOR UPDATE", [UUID(user.id)])

            assert auth_service.authenticate(token).user.id == user.id

        assert personal_token_service.list_tokens(user.id).tokens[0].last_used_at is not None

    def test_revoke_is_for_the_owner_and_once(
        self, personal_token_service: PersonalTokenService, user: UserResponse, admin: UserResponse
    ) -> None:
        """
        Another user's token, an unknown id, one that is not a UUID and a token already revoked
        are all "not found".
        """
        created: PersonalTokenCreated = make(personal_token_service, user)

        for owner, token_id in (
            (admin.id, created.id),
            (user.id, UNKNOWN_ID),
            (user.id, "not-a-uuid"),
        ):
            with raises(PersonalTokenNotFoundError):
                personal_token_service.revoke(owner, token_id)

        personal_token_service.revoke(user.id, created.id)

        with raises(PersonalTokenNotFoundError):
            personal_token_service.revoke(user.id, created.id)


class TestRoutes:
    """
    Tests for the routes under /users/me/tokens.
    """

    def test_create_use_list_revoke(self, client: TestClient, user: UserResponse) -> None:
        """
        A token is shown once, works where an access token does, appears in the list without
        itself, and gets a 401 like any bad token once revoked.
        """
        headers: dict[str, str] = login(client, user.email, USER_PASSWORD)
        created: Response = client.post(TOKENS_PATH, json={"name": " CI "}, headers=headers)
        body: dict[str, Any] = created.json()
        lifetime: timedelta = datetime.fromisoformat(body["expires_at"]) - datetime.now(UTC)

        assert created.status_code == 201
        assert created.headers["cache-control"] == "no-store"
        assert (body["name"], body["scope"], body["last_used_at"]) == ("CI", "read", None)
        assert timedelta(days=89, hours=23) < lifetime <= timedelta(days=90)

        token: str = body.pop("token")

        assert client.get("/users/me", headers=bearer(token)).json()["id"] == user.id

        listed: Response = client.get(TOKENS_PATH, headers=headers)

        assert listed.status_code == 200
        assert token not in listed.text
        assert sha256(token.encode()).hexdigest() not in listed.text
        assert len(listed.json()["tokens"]) == 1
        assert listed.json()["tokens"][0].pop("last_used_at") is not None
        assert set(listed.json()["tokens"][0]) == set(body)

        assert client.delete(f"{TOKENS_PATH}/{body['id']}", headers=headers).status_code == 204
        assert client.get(TOKENS_PATH, headers=headers).json() == {"tokens": []}

        refused: Response = client.get("/users/me", headers=bearer(token))
        garbage: Response = client.get("/users/me", headers=bearer("garbage"))

        assert refused.status_code == garbage.status_code == 401
        assert refused.json() == garbage.json()
        assert refused.headers["www-authenticate"] == "Bearer"

    def test_profile_shows_the_token_scope(
        self, client: TestClient, live: PersonalTokenService, user: UserResponse
    ) -> None:
        """
        GET /users/me says what the request's token may do, null after a login, and nothing else
        about it. No other route has the field.
        """
        logged_in: dict[str, str] = login(client, "bia@example.com", USER_PASSWORD)
        write: dict[str, str] = bearer(make(live, user, scope=TokenScope.READ_WRITE).token)
        read: dict[str, str] = bearer(make(live, user).token)

        scopes: list[str | None] = [
            client.get("/users/me", headers=headers).json()["token_scope"]
            for headers in (logged_in, read, write)
        ]

        assert scopes == [None, "read", "read:write"]
        assert set(client.get("/users/me", headers=read).json()) == {
            *UserResponse.model_fields,
            "token_scope",
        }

        for headers in (logged_in, write):
            updated: Response = client.put("/users/me", json={"name": "Bia Lima"}, headers=headers)

            assert set(updated.json()) == set(UserResponse.model_fields)

    def test_expired_token_is_listed(
        self,
        client: TestClient,
        user: UserResponse,
        live: PersonalTokenService,
        db: Connection,
    ) -> None:
        """
        An expired token stays in the list, so its owner sees why a program stopped working.
        """
        created: PersonalTokenCreated = make(live, user)

        db.execute("UPDATE personal_access_tokens SET expires_at = now()")

        listed: Response = client.get(TOKENS_PATH, headers=login(client, user.email, USER_PASSWORD))

        assert client.get("/users/me", headers=bearer(created.token)).status_code == 401
        assert [token["id"] for token in listed.json()["tokens"]] == [created.id]

    def test_other_users_tokens_do_not_exist(
        self,
        client: TestClient,
        user: UserResponse,
        admin: UserResponse,
        live: PersonalTokenService,
    ) -> None:
        """
        Not even an admin sees or revokes someone else's token: its id answers like an unknown one.
        """
        created: PersonalTokenCreated = make(live, user)
        headers: dict[str, str] = login(client, admin.email, ADMIN_PASSWORD)
        theirs: Response = client.delete(f"{TOKENS_PATH}/{created.id}", headers=headers)
        unknown: Response = client.delete(f"{TOKENS_PATH}/{UNKNOWN_ID}", headers=headers)

        assert theirs.status_code == unknown.status_code == 404
        assert theirs.text.replace(created.id, UNKNOWN_ID) == unknown.text
        assert client.get(TOKENS_PATH, headers=headers).json() == {"tokens": []}
        assert client.get("/users/me", headers=bearer(created.token)).status_code == 200

    def test_limit_is_409(
        self, client: TestClient, user: UserResponse, live: PersonalTokenService
    ) -> None:
        """
        A token beyond the limit is a 409.
        """
        headers: dict[str, str] = login(client, user.email, USER_PASSWORD)

        for _ in range(MAX_PERSONAL_TOKENS):
            make(live, user)

        assert client.post(TOKENS_PATH, json={"name": "CI"}, headers=headers).status_code == 409

    def test_owner_deleted_during_the_request(
        self,
        client: TestClient,
        user: UserResponse,
        service: UserService,
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        An owner deleted between authentication and the creation gets the 401 of the next request.
        """
        headers: dict[str, str] = login(client, user.email, USER_PASSWORD)
        real: Any = PersonalTokenService.create

        def create(*arguments: Any) -> Any:
            """
            Delete the user, then go on.

            Args:
                *arguments (Any): The call's arguments.

            Returns:
                Any: What the real method returns.
            """
            service.delete_user(user.id)

            return real(*arguments)

        monkeypatch.setattr(PersonalTokenService, "create", create)

        response: Response = client.post(TOKENS_PATH, json={"name": "CI"}, headers=headers)

        assert response.status_code == 401

    @mark.parametrize(
        ("body", "field"),
        [
            ({}, "name"),
            ({"name": "  "}, "name"),
            ({"name": "x" * 101}, "name"),
            ({"name": "a\x00b"}, "name"),
            ({"name": "a\nb"}, "name"),
            ({"name": "CI", "scope": "admin"}, "scope"),
            ({"name": "CI", "expires_in_days": 0}, "expires_in_days"),
            ({"name": "CI", "expires_in_days": 366}, "expires_in_days"),
            ({"name": "CI", "expires_in_days": None}, "expires_in_days"),
        ],
    )
    def test_invalid_payload(
        self, client: TestClient, user: UserResponse, body: dict[str, Any], field: str
    ) -> None:
        """
        A bad name, scope or lifetime is a 422 on that field; every token must expire.
        """
        response: Response = client.post(
            TOKENS_PATH, json=body, headers=login(client, user.email, USER_PASSWORD)
        )

        assert response.status_code == 422
        assert [error["loc"] for error in response.json()["detail"]] == [["body", field]]
        assert set(response.json()["detail"][0]) == {"type", "loc", "msg"}

    @mark.parametrize("days", [1, 365])
    def test_lifetime_limits(self, client: TestClient, user: UserResponse, days: int) -> None:
        """
        The shortest and the longest lifetimes are accepted.
        """
        response: Response = client.post(
            TOKENS_PATH,
            json={"name": "x" * 100, "scope": "read:write", "expires_in_days": days},
            headers=login(client, user.email, USER_PASSWORD),
        )

        assert response.status_code == 201
        assert response.json()["scope"] == "read:write"

    def test_no_token_in_the_log(self, client: TestClient, user: UserResponse) -> None:
        """
        Creating, using, refusing and revoking a token logs neither it nor its hash.
        """
        messages: list[str] = []
        sink: int = logger.add(messages.append, level="TRACE")

        try:
            headers: dict[str, str] = login(client, user.email, USER_PASSWORD)
            body: dict[str, Any] = client.post(
                TOKENS_PATH, json={"name": "CI"}, headers=headers
            ).json()

            client.get("/users/me", headers=bearer(body["token"]))
            client.put("/users/me", json={"name": "Bia Lima"}, headers=bearer(body["token"]))
            client.delete(f"{TOKENS_PATH}/{body['id']}", headers=headers)
            client.get("/users/me", headers=bearer(body["token"]))
            client.get("/users/me", headers=bearer(UNKNOWN_TOKEN))
        finally:
            logger.remove(sink)

        log: str = "".join(messages)

        assert "Personal token created" in log
        assert "Personal token revoked" in log
        assert "revoked personal token" in log

        for token in (body["token"], UNKNOWN_TOKEN):
            assert token not in log
            assert sha256(token.encode()).hexdigest() not in log


def operations() -> set[str]:
    """
    List every route of the app.

    Returns:
        set[str]: The method and path template of each.
    """
    return {
        f"{method.upper()} {path}"
        for path, methods in app.openapi()["paths"].items()
        for method in methods
    }


class TestScopes:
    """
    Tests for what a personal token may do, on every route.
    """

    def test_every_route_is_classified(self) -> None:
        """
        Each route is in exactly one group, so a new one cannot be left out of the tests below.
        """
        groups: list[set[str]] = [PUBLIC, READ, WRITE, LOGIN_ONLY]

        assert set().union(*groups) == operations()
        assert sum(len(group) for group in groups) == len(operations())
        assert all(name.startswith("GET ") for name in READ)

    @mark.parametrize("name", sorted(READ | WRITE | LOGIN_ONLY))
    @mark.parametrize("scope", list(TokenScope))
    def test_route(
        self,
        client: TestClient,
        admin: UserResponse,
        user: UserResponse,
        pending: UserResponse,
        live: PersonalTokenService,
        name: str,
        scope: TokenScope,
    ) -> None:
        """
        An admin's token passes exactly where its scope allows, and gets a 403 anywhere else. A
        login gets through everywhere.
        """
        created: PersonalTokenCreated = make(live, admin, scope)
        method, template = name.split(" ")
        target: UserResponse = pending if template.endswith("/invite") else user
        path: str = template.format(user_id=target.id, token_id=created.id)
        allowed: bool = name in READ or (name in WRITE and scope == TokenScope.READ_WRITE)
        response: Response = client.request(
            method, path, json=BODIES.get(name), headers=bearer(created.token)
        )

        if allowed:
            assert response.is_success
        else:
            assert response.status_code == 403
            assert "personal token" in response.json()["detail"]

            access: dict[str, str] = login(client, admin.email, ADMIN_PASSWORD)

            assert client.request(method, path, json=BODIES.get(name), headers=access).is_success

    @mark.parametrize("scope", list(TokenScope))
    def test_token_never_sets_a_password(
        self,
        client: TestClient,
        admin: UserResponse,
        user: UserResponse,
        live: PersonalTokenService,
        scope: TokenScope,
    ) -> None:
        """
        An admin's token cannot set a password, not even their own, nor create a user with one:
        with it, a leaked token could log in and renew itself. The rest of the request is refused
        too.
        """
        token: str = make(live, admin, scope).token

        for target in (admin, user):
            response: Response = client.put(
                f"/users/{target.id}",
                json={"name": "Outra Lima", "password": "Novo@12345"},
                headers=bearer(token),
            )

            assert response.status_code == 403
            assert (
                client.get(f"/users/{target.id}", headers=bearer(token)).json()["name"]
                == target.name
            )

        created: Response = client.post(
            "/users", json={**NEW_USER, "password": "Caio@1234"}, headers=bearer(token)
        )

        assert created.status_code == 403
        assert client.get("/users", headers=bearer(token)).json()["total"] == 2
        assert login(client, admin.email, ADMIN_PASSWORD)
        assert login(client, user.email, USER_PASSWORD)

    def test_token_never_guesses_the_current_password(
        self, client: TestClient, user: UserResponse, live: PersonalTokenService
    ) -> None:
        """
        A personal token is refused before the current password is checked, so a wrong one is not
        counted, and a right one changes nothing.
        """
        token: str = make(live, user, TokenScope.READ_WRITE).token

        for current in ("Wrong@1234", USER_PASSWORD):
            response: Response = client.put(
                "/users/me/password",
                json={"current_password": current, "new_password": "Novo@12345"},
                headers=bearer(token),
            )

            assert response.status_code == 403

        assert live.users.get_by_id(user.id)["failed_login_attempts"] == 0
        assert login(client, user.email, USER_PASSWORD)

    def test_scope_does_not_give_a_role(
        self, client: TestClient, user: UserResponse, live: PersonalTokenService
    ) -> None:
        """
        A plain user's `read:write` token is still a plain user's.
        """
        token: str = make(live, user, TokenScope.READ_WRITE).token

        assert client.get("/users", headers=bearer(token)).status_code == 403
        assert client.delete(f"/users/{user.id}", headers=bearer(token)).status_code == 403

    @fixture()
    def future(self, client: TestClient) -> Iterator[TestClient]:
        """
        An app with routes added later, on the same dependencies.

        Args:
            client (TestClient): The test client, for its overrides.

        Yields:
            TestClient: A client of that app.
        """
        later: FastAPI = FastAPI()
        later.dependency_overrides = app.dependency_overrides

        @later.get("/plain")
        def plain(_: CurrentUser) -> None:
            """
            A route on the default dependency.
            """

        @later.get("/admin")
        def admin_only(_: AdminUser) -> None:
            """
            An admin route on the default dependency.
            """

        @later.api_route("/open", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
        def opened(_: CurrentUserOrToken) -> None:
            """
            A route that accepts a personal token.
            """

        @later.post("/admin-open")
        def admin_opened(_: AdminUserOrToken) -> None:
            """
            An admin route that accepts a personal token.
            """

        yield TestClient(later)

    def test_a_route_added_later_is_safe(
        self, future: TestClient, admin: UserResponse, live: PersonalTokenService
    ) -> None:
        """
        A route that says nothing about personal tokens refuses them, and one that accepts them
        holds a `read` token to GET without any check of its own.
        """
        read: dict[str, str] = bearer(make(live, admin).token)
        write: dict[str, str] = bearer(make(live, admin, TokenScope.READ_WRITE).token)

        for headers in (read, write):
            assert future.get("/plain", headers=headers).status_code == 403
            assert future.get("/admin", headers=headers).status_code == 403
            assert future.get("/open", headers=headers).status_code == 200

        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert future.request(method, "/open", headers=read).status_code == 403
            assert future.request(method, "/open", headers=write).status_code == 200

        assert future.post("/admin-open", headers=read).status_code == 403
        assert future.post("/admin-open", headers=write).status_code == 200
