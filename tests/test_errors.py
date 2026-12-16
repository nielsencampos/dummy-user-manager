"""
Error Response Tests

The body of a 422 (what is wrong, never the rejected input), the readiness check, and the
descriptions and error responses the OpenAPI schema declares for every route.
"""

from __future__ import annotations

from collections.abc import Iterator
from json import dumps
from threading import Event
from time import monotonic
from typing import Any, Final

from anyio import create_task_group, fail_after, run, sleep, to_thread
from anyio.to_thread import current_default_thread_limiter
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncClient, Response
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from loguru import logger
from psycopg import OperationalError
from pytest import MonkeyPatch, fixture, mark

from dummy_user_manager import main
from dummy_user_manager.db import Database
from dummy_user_manager.main import app
from dummy_user_manager.schemas import UserResponse

from .conftest import ADMIN_PASSWORD, BREACHED_PASSWORD, USER_PASSWORD

# In no message of Pydantic's or ours, so finding one of these means the input was quoted.
MARKS: Final[str] = "§¤¶#%;!"
USER: Final[set[str]] = {"401", "403"}
ERRORS: Final[dict[str, set[str]]] = {
    "POST /auth/token": {"401", "403", "422"},
    "POST /auth/refresh": {"401", "403", "422"},
    "POST /auth/logout": {"422"},
    "POST /auth/accept-invite": {"400", "422"},
    "GET /users/me": USER,
    "PUT /users/me": USER | {"409", "422"},
    "PUT /users/me/password": USER | {"400", "422"},
    "GET /users/me/tokens": USER,
    "POST /users/me/tokens": USER | {"409", "422"},
    "DELETE /users/me/tokens/{token_id}": USER | {"404", "422"},
    "GET /users": USER | {"422"},
    "POST /users": USER | {"409", "422"},
    "POST /users/{user_id}/invite": USER | {"404", "409", "422"},
    "GET /users/{user_id}": USER | {"404", "422"},
    "PUT /users/{user_id}": USER | {"404", "409", "422"},
    "PATCH /users/{user_id}/inactivate": USER | {"404", "409", "422"},
    "PATCH /users/{user_id}/reactivate": USER | {"404", "422"},
    "PATCH /users/{user_id}/unblock": USER | {"404", "422"},
    "DELETE /users/{user_id}": USER | {"404", "409", "422"},
    "GET /health": set(),
    "GET /health/ready": {"503"},
}


@fixture()
def admin_headers(client: TestClient, admin: UserResponse) -> dict[str, str]:
    """
    The Authorization header of a logged in admin.

    Args:
        client (TestClient): Test client fixture on the test database.
        admin (UserResponse): An active admin.

    Returns:
        dict[str, str]: The header.
    """
    login: Response = client.post(
        "/auth/token", data={"username": admin.email, "password": ADMIN_PASSWORD}
    )

    return {"Authorization": f"Bearer {login.json()['access_token']}"}


class TestValidationErrors:
    """
    Tests for the 422 body.
    """

    @mark.parametrize(
        ("body", "loc"),
        [
            ({"name": "Al1ce §¤", "email": "a@example.com", "password": "Secret@123"}, "name"),
            ({"name": "Al Li", "email": "a§¤@example.com;", "password": "Secret@123"}, "email"),
            ({"name": "Al Li", "email": "a@exam!ple.com", "password": "Secret@123"}, "email"),
            ({"name": "Al Li", "email": "a@example.com", "password": "weak§¤"}, "password"),
            ({"name": "Al Li", "email": "a@example.com", "password": "§¤weakweak"}, "password"),
            ({"name": "Al Li", "email": "a@example.com", "password": ["§¤"]}, "password"),
            (
                {
                    "name": "Al Li",
                    "email": "a@example.com",
                    "password": "Secret@123",
                    "role": "boss§¤",
                },
                "role",
            ),
        ],
    )
    def test_says_what_is_wrong_and_never_the_input(
        self, client: TestClient, admin_headers: dict[str, str], body: dict[str, Any], loc: str
    ) -> None:
        """
        Each error has a type, a location and a message, and nothing quotes what was sent.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin_headers (dict[str, str]): An admin's Authorization header.
            body (dict[str, Any]): A payload with one invalid field.
            loc (str): That field.
        """
        response: Response = client.post("/users", json=body, headers=admin_headers)

        assert response.status_code == 422

        errors: list[dict[str, Any]] = response.json()["detail"]

        assert [error["loc"] for error in errors] == [["body", loc]]
        assert set(errors[0]) == {"type", "loc", "msg"}
        assert not set(MARKS) & set(errors[0]["msg"])

    def test_other_places_do_not_quote_it_either(
        self, client: TestClient, admin_headers: dict[str, str]
    ) -> None:
        """
        The same goes for a query parameter, for malformed JSON and for a form.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin_headers (dict[str, str]): An admin's Authorization header.
        """
        responses: list[Response] = [
            client.get("/users", params={"limit": "§¤", "is_active": "§¤"}, headers=admin_headers),
            client.post(
                "/auth/refresh",
                content='{"refresh_token": §¤}'.encode(),
                headers={"Content-Type": "application/json"},
            ),
            client.post("/auth/token", data={"username": "§¤", "grant_type": "§¤"}),
            client.post("/auth/logout", json="§¤"),
            client.post("/auth/accept-invite", json={"invite": "§¤" * 50, "password": "§¤"}),
        ]

        for response in responses:
            assert response.status_code == 422
            assert not set(MARKS) & set(response.text)

            for error in response.json()["detail"]:
                assert set(error) == {"type", "loc", "msg"}

    @given(email=st.text(alphabet=MARKS + "@. a-", min_size=1, max_size=40))
    @settings(
        suppress_health_check=[
            HealthCheck.function_scoped_fixture,
            HealthCheck.differing_executors,  # once per engine, each on an instance of the class
        ]
    )
    def test_no_email_message_quotes_the_input(
        self, client: TestClient, admin_headers: dict[str, str], email: str
    ) -> None:
        """
        Whatever is wrong with an email, the message is the same one: the library's own would name
        the characters it refuses.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin_headers (dict[str, str]): An admin's Authorization header.
            email (str): A string of characters no message contains; hardly ever a valid email.
        """
        response: Response = client.put(
            "/users/me", json={"email": email, "name": "invalid1"}, headers=admin_headers
        )
        messages: dict[str, str] = {
            error["loc"][-1]: error["msg"] for error in response.json()["detail"]
        }

        assert response.status_code == 422
        assert messages.get("email") in {None, "Value error, Email must be a valid email address."}

    def test_email_of_another_type_keeps_its_error(
        self, client: TestClient, admin_headers: dict[str, str]
    ) -> None:
        """
        A number is not text: the type of the error says so, as for any other string.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin_headers (dict[str, str]): An admin's Authorization header.
        """
        response: Response = client.put("/users/me", json={"email": 5}, headers=admin_headers)

        assert response.status_code == 422
        assert response.json()["detail"][0]["type"] == "string_type"


class TestReadiness:
    """
    Tests for GET /health/ready.
    """

    def test_ready(self, client: TestClient) -> None:
        """
        It answers 200 without a token while the database answers.

        Args:
            client (TestClient): Test client fixture on the test database.
        """
        response: Response = client.get("/health/ready")

        assert response.status_code == 200
        assert response.json() == {"status": "ok"}

    def test_database_error(self, client: TestClient, monkeypatch: MonkeyPatch) -> None:
        """
        A failed query is a 503 that does not repeat the driver's message, in the answer nor in
        the log. The liveness check does not depend on the database.

        Args:
            client (TestClient): Test client fixture on the test database.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """

        def refuse(_: Database) -> None:
            """
            Fail as a database that is down.

            Args:
                _ (Database): Ignored.

            Raises:
                OperationalError: Always.
            """
            raise OperationalError("connection to server at secret-host failed")

        monkeypatch.setattr(Database, "ping", refuse)

        messages: list[str] = []
        sink: int = logger.add(messages.append, format="{message}")

        try:
            response: Response = client.get("/health/ready")
        finally:
            logger.remove(sink)

        assert response.status_code == 503
        assert response.json() == {"detail": "Database unavailable."}
        assert messages == ["Not ready — reason='OperationalError'.\n"]
        assert client.get("/health").status_code == 200

    def test_health_needs_no_thread(self, monkeypatch: MonkeyPatch) -> None:
        """
        With every thread of the server taken, as by logins on a frozen database, both checks still
        answer: `/health` at once, and `/health/ready` by its own time limit. Otherwise Kubernetes
        restarts pods that are fine.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        release: Event = Event()
        answers: dict[str, int] = {}

        monkeypatch.setattr(app.state, "database", Database(lambda: None, None), raising=False)  # type: ignore[arg-type]
        monkeypatch.setattr(Database, "ping", lambda _: None)

        async def check() -> None:
            """
            Take the only thread, then ask for both checks.
            """
            current_default_thread_limiter().total_tokens = 1

            async with (
                AsyncClient(transport=ASGITransport(app), base_url="http://test") as http,
                create_task_group() as tasks,
            ):
                tasks.start_soon(to_thread.run_sync, release.wait, 10)

                while not current_default_thread_limiter().borrowed_tokens:
                    await sleep(0.01)

                try:
                    with fail_after(2):
                        for path in ("/health", "/health/ready"):
                            answers[path] = (await http.get(path)).status_code
                finally:
                    release.set()

        run(check)

        assert answers == {"/health": 200, "/health/ready": 200}

    def test_database_that_never_answers(
        self, client: TestClient, monkeypatch: MonkeyPatch
    ) -> None:
        """
        A query that hangs is a 503 once the timeout passes, not a request that hangs too.

        Args:
            client (TestClient): Test client fixture on the test database.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        release: Event = Event()

        monkeypatch.setattr(main, "READINESS_TIMEOUT_SECONDS", 0.2)
        monkeypatch.setattr(Database, "ping", lambda _: release.wait(5))

        started: float = monotonic()

        try:
            response: Response = client.get("/health/ready")
            elapsed: float = monotonic() - started
        finally:
            release.set()

        assert response.status_code == 503
        assert elapsed < 3

    def test_one_query_at_a_time(self, client: TestClient, monkeypatch: MonkeyPatch) -> None:
        """
        While a query hangs, the checks that follow are a 503 in time and run none of their own:
        the route is public, so each would otherwise cost a thread and a connection. Once the
        query ends, the next check runs again.

        Args:
            client (TestClient): Test client fixture on the test database.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        release: Event = Event()
        queries: list[Database] = []

        def hang(database: Database) -> None:
            """
            Record the query and wait, as on a database that never answers.

            Args:
                database (Database): The database queried.
            """
            queries.append(database)
            release.wait(10)

        monkeypatch.setattr(main, "READINESS_TIMEOUT_SECONDS", 0.2)
        monkeypatch.setattr(Database, "ping", hang)

        try:
            answers: list[int] = [client.get("/health/ready").status_code for _ in range(4)]
            hung: int = len(queries)
        finally:
            release.set()

        assert answers == [503] * 4
        assert hung == 1
        assert client.get("/health/ready").status_code == 200
        assert len(queries) == 2


class TestOpenApi:
    """
    Tests for the contract the OpenAPI schema publishes.
    """

    @fixture()
    def operations(self) -> dict[str, dict[str, Any]]:
        """
        Every operation of the schema, by method and path.

        Returns:
            dict[str, dict[str, Any]]: The operations.
        """
        return {
            f"{method.upper()} {path}": operation
            for path, methods in app.openapi()["paths"].items()
            for method, operation in methods.items()
        }

    def test_every_route_declares_its_errors(self, operations: dict[str, dict[str, Any]]) -> None:
        """
        Each route lists exactly the errors it may answer, each with a description.

        Args:
            operations (dict[str, dict[str, Any]]): The schema's operations.
        """
        declared: dict[str, set[str]] = {
            name: {code for code in operation["responses"] if code >= "400"}
            for name, operation in operations.items()
        }

        assert declared == ERRORS

        for operation in operations.values():
            for response in operation["responses"].values():
                assert response["description"]

    def test_descriptions_are_for_readers_of_the_api(
        self, operations: dict[str, dict[str, Any]]
    ) -> None:
        """
        Every route has a description, and none is a Python docstring.

        Args:
            operations (dict[str, dict[str, Any]]): The schema's operations.
        """
        for name, operation in operations.items():
            assert operation["description"].endswith("."), name
            assert "Args:" not in operation["description"], name

    def test_validation_errors_have_their_real_shape(self) -> None:
        """
        The schema describes the 422 the API sends, not FastAPI's, which has the input.
        """
        schemas: dict[str, Any] = app.openapi()["components"]["schemas"]

        assert set(schemas["ValidationErrorItem"]["properties"]) == {"type", "loc", "msg"}
        assert "HTTPValidationError" not in schemas
        assert "ValidationError" not in schemas
        assert '"input"' not in dumps(schemas)

    def test_breached_password_is_the_other_422(
        self,
        client: TestClient,
        admin_headers: dict[str, str],
        operations: dict[str, dict[str, Any]],
    ) -> None:
        """
        The routes that set a password also answer 422 with one message, and the schema says so.

        Args:
            client (TestClient): Test client fixture on the test database.
            admin_headers (dict[str, str]): An admin's Authorization header.
            operations (dict[str, dict[str, Any]]): The schema's operations.
        """
        response: Response = client.put(
            "/users/me/password",
            json={"current_password": ADMIN_PASSWORD, "new_password": BREACHED_PASSWORD},
            headers=admin_headers,
        )

        assert response.status_code == 422
        assert isinstance(response.json()["detail"], str)

        for name in ("POST /users", "PUT /users/{user_id}", "PUT /users/me/password"):
            content: dict[str, Any] = operations[name]["responses"]["422"]["content"]
            options: list[dict[str, str]] = content["application/json"]["schema"]["anyOf"]

            assert {option["$ref"].rsplit("/", 1)[-1] for option in options} == {
                "ValidationErrorResponse",
                "ErrorResponse",
            }


@fixture()
def broken_client(client: TestClient, monkeypatch: MonkeyPatch) -> Iterator[TestClient]:
    """
    A client of an app whose database fails in a way no route expects, and that answers 500 as a
    server would, instead of raising in the test.

    Args:
        client (TestClient): Test client fixture, for its overrides.
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

    Yields:
        TestClient: The client.
    """

    def fail(*_: Any) -> None:
        """
        Fail as a bug would.

        Args:
            *_ (Any): Ignored.

        Raises:
            RuntimeError: Always.
        """
        raise RuntimeError("secret detail")

    monkeypatch.setattr(Database, "connection", fail)

    yield TestClient(app, raise_server_exceptions=False)


def test_unhandled_error_gets_the_security_headers(
    broken_client: TestClient, client: TestClient
) -> None:
    """
    An unhandled exception is a 500 with every security header and without its message. The log has
    the class and the place, and not the message: a driver's may have a row of the database in it.
    """
    messages: list[str] = []
    sink: int = logger.add(messages.append, format="{message}")
    form: dict[str, str] = {"username": "bia@example.com", "password": USER_PASSWORD}

    try:
        response: Response = broken_client.post("/auth/token", data=form)
    finally:
        logger.remove(sink)

    assert response.status_code == 500
    assert response.text == "Internal Server Error"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["content-security-policy"].startswith("default-src 'none'")
    assert response.headers["cache-control"] == "no-store"

    assert len(messages) == 1
    assert "error='RuntimeError', at='" in messages[0]
    assert "db/database.py:" in messages[0]
    assert "secret detail" not in messages[0]
