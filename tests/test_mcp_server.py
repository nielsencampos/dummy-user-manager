"""
MCP Server Tests

The MCP server and its read-only tools, driven by the SDK's in-process client. Its HTTP calls go to
the app through an ASGI transport, on the same test database as the other tests, so no network is
used: each tool, a token that is refused, a non-admin account, clean API errors, and that no
password, hash or token appears in what a tool returns. The tools that change users are in
test_mcp_write_tools.py.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from hashlib import sha256
from json import dumps
from typing import Any, Final

from anyio import run
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncBaseTransport, ConnectError, MockTransport, Request, Response
from loguru import logger
from mcp import Client
from mcp.types import CallToolResult
from psycopg import Connection
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.core import ConfigurationError
from dummy_user_manager.db import Database
from dummy_user_manager.main import app
from dummy_user_manager.mcp_server import (
    ApiClient,
    McpSettings,
    build_server,
    check_api_url,
    load_mcp_settings,
)
from dummy_user_manager.mcp_server import server as server_module
from dummy_user_manager.repositories import PersonalTokenRepository, UserRepository
from dummy_user_manager.schemas import PersonalTokenCreate, TokenScope, UserCreate, UserResponse
from dummy_user_manager.services import PersonalTokenService, UserService

from .conftest import ADMIN_PASSWORD, USER_PASSWORD

API_URL: Final[str] = "http://127.0.0.1:8000"
USER_FIELDS: Final[set[str]] = set(UserResponse.model_fields)
UNKNOWN_TOKEN: Final[str] = "dum_pat_" + "x" * 43
TOOLS: Final[set[str]] = {"whoami", "list_users", "get_user", "user_counts"}


class RecordingTransport(AsyncBaseTransport):
    """
    Sends requests to the app through ASGI and records their method and path.
    """

    def __init__(self) -> None:
        """
        Initialize the transport with an empty record.
        """
        self.inner: ASGITransport = ASGITransport(app=app)
        self.calls: list[str] = []

    async def handle_async_request(self, request: Request) -> Response:
        """
        Record the request and pass it to the app.

        Args:
            request (Request): The outgoing request.

        Returns:
            Response: The app's response.
        """
        self.calls.append(f"{request.method} {request.url.path}")

        return await self.inner.handle_async_request(request)


@fixture()
def transport(client: TestClient) -> RecordingTransport:
    """
    A recording ASGI transport to the app, on the test database of `client`.

    Args:
        client (TestClient): Sets the app's database and settings overrides.

    Returns:
        RecordingTransport: The transport.
    """
    return RecordingTransport()


def make_api(token: str, transport: AsyncBaseTransport) -> ApiClient:
    """
    Build an API client for the given token and transport.

    Args:
        token (str): The personal token.
        transport (AsyncBaseTransport): Where the requests go.

    Returns:
        ApiClient: The client.
    """
    return ApiClient(McpSettings(api_url=API_URL, token=token), transport)


def make_token(database: Database, owner: UserResponse, scope: TokenScope = TokenScope.READ) -> str:
    """
    Create a personal token.

    Args:
        database (Database): The test Database.
        owner (UserResponse): The token's owner.
        scope (TokenScope): The scope; `read` is all the read-only tools need.

    Returns:
        str: The token.
    """
    service: PersonalTokenService = PersonalTokenService(
        PersonalTokenRepository(database), UserRepository(database)
    )

    return service.create(owner.id, PersonalTokenCreate(name="MCP server", scope=scope)).token


@fixture()
def admin_token(database: Database, admin: UserResponse) -> str:
    """
    A `read` token of the admin.

    Args:
        database (Database): The test Database fixture.
        admin (UserResponse): An active admin.

    Returns:
        str: The token.
    """
    return make_token(database, admin)


def drive(api: ApiClient, scenario: Callable[[Client], Awaitable[Any]]) -> Any:
    """
    Connect an in-process MCP client to a server on `api`, run the scenario, then close both.

    Args:
        api (ApiClient): The API client the server uses.
        scenario (Callable[[Client], Awaitable[Any]]): What to do with the MCP client.

    Returns:
        Any: What the scenario returns.
    """

    async def main() -> Any:
        """
        Run the scenario inside the client's context.

        Returns:
            Any: What the scenario returns.
        """
        try:
            async with Client(build_server(api)) as mcp:
                return await scenario(mcp)
        finally:
            await api.aclose()

    return run(main)


def call(api: ApiClient, tool: str, arguments: dict[str, Any] | None = None) -> CallToolResult:
    """
    Call one tool and return its result.

    Args:
        api (ApiClient): The API client the server uses.
        tool (str): The tool's name.
        arguments (dict[str, Any] | None): The tool's arguments.

    Returns:
        CallToolResult: The result.
    """
    return drive(api, lambda mcp: mcp.call_tool(tool, arguments))


def error_text(result: CallToolResult) -> str:
    """
    Return the text of a failed tool call.

    Args:
        result (CallToolResult): A result with is_error set.

    Returns:
        str: The error text.
    """
    assert result.is_error

    return " ".join(getattr(block, "text", "") for block in result.content)


def test_tools_are_listed_read_only(admin_token: str, transport: RecordingTransport) -> None:
    """
    With a `read` token the four tools are listed, each marked read-only and not destructive.
    """
    api: ApiClient = make_api(admin_token, transport)
    tools: list[Any] = drive(api, lambda mcp: mcp.list_tools()).tools

    assert {tool.name for tool in tools} == TOOLS

    for tool in tools:
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.output_schema is not None


def test_whoami(admin: UserResponse, admin_token: str, transport: RecordingTransport) -> None:
    """
    whoami returns the signed-in account as structured content, without its password.
    """
    result: CallToolResult = call(make_api(admin_token, transport), "whoami")

    assert not result.is_error
    assert result.structured_content is not None
    assert set(result.structured_content) == USER_FIELDS
    assert result.structured_content["id"] == admin.id
    assert result.structured_content["role"] == "admin"


def test_list_users_with_filters(
    admin: UserResponse, user: UserResponse, admin_token: str, transport: RecordingTransport
) -> None:
    """
    list_users passes the filters on and returns the page with its total.
    """
    result: CallToolResult = call(
        make_api(admin_token, transport),
        "list_users",
        {"limit": 5, "name": "souza", "is_active": True},
    )

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["total"] == 1
    assert result.structured_content["limit"] == 5
    assert [found["id"] for found in result.structured_content["users"]] == [user.id]
    assert set(result.structured_content["users"][0]) == USER_FIELDS


@mark.parametrize(
    "arguments",
    [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"name": ""}, {"email": "x" * 256}],
)
def test_list_users_rejects_invalid_arguments(
    admin: UserResponse, admin_token: str, transport: RecordingTransport, arguments: dict[str, Any]
) -> None:
    """
    Arguments outside the limits fail before any request reaches the API.
    """
    result: CallToolResult = call(make_api(admin_token, transport), "list_users", arguments)

    assert result.is_error
    assert transport.calls == []


def test_get_user(
    admin: UserResponse, user: UserResponse, admin_token: str, transport: RecordingTransport
) -> None:
    """
    get_user returns one user by id.
    """
    result: CallToolResult = call(
        make_api(admin_token, transport), "get_user", {"user_id": user.id}
    )

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["email"] == "bia@example.com"
    assert set(result.structured_content) == USER_FIELDS


def test_get_user_not_found(
    admin: UserResponse, admin_token: str, transport: RecordingTransport
) -> None:
    """
    An unknown id becomes a tool error with the API's message.
    """
    missing: str = "00000000-0000-4000-8000-000000000000"
    result: CallToolResult = call(
        make_api(admin_token, transport),
        "get_user",
        {"user_id": missing},
    )

    assert missing in error_text(result)
    assert "not found" in error_text(result).lower()


@mark.parametrize("user_id", ["../auth/token", "not-a-uuid", "me"])
def test_get_user_rejects_what_is_not_a_uuid(
    admin: UserResponse, admin_token: str, transport: RecordingTransport, user_id: str
) -> None:
    """
    An id that is not a UUID never becomes a path, so it cannot reach another route.
    """
    result: CallToolResult = call(
        make_api(admin_token, transport),
        "get_user",
        {"user_id": user_id},
    )

    assert result.is_error
    assert transport.calls == []


def test_user_counts(
    admin: UserResponse,
    user: UserResponse,
    service: UserService,
    repository: UserRepository,
    admin_token: str,
    transport: RecordingTransport,
    monkeypatch: MonkeyPatch,
) -> None:
    """
    user_counts reads every page and counts by role and status.
    """
    inactive: UserResponse = service.create_user(
        UserCreate(name="Caio Lima", email="caio@example.com", password=USER_PASSWORD)
    )
    blocked: UserResponse = service.create_user(
        UserCreate(name="Davi Rocha", email="davi@example.com", password=USER_PASSWORD)
    )
    service.inactivate_user(inactive.id)
    repository.block(blocked.id)
    monkeypatch.setattr(server_module, "PAGE_SIZE", 1)

    result: CallToolResult = call(make_api(admin_token, transport), "user_counts")

    assert not result.is_error
    assert result.structured_content == {
        "total": 4,
        "admins": 1,
        "users": 3,
        "active": 3,
        "inactive": 1,
        "blocked": 1,
    }
    assert transport.calls.count("GET /users") == 4


def test_non_admin_gets_only_whoami(
    database: Database, user: UserResponse, transport: RecordingTransport
) -> None:
    """
    A user-role account can call whoami; the admin tools return a clean permission error.
    """
    api: ApiClient = make_api(make_token(database, user), transport)

    async def scenario(mcp: Client) -> list[CallToolResult]:
        """
        Call every tool.

        Args:
            mcp (Client): The MCP client.

        Returns:
            list[CallToolResult]: The results, in order.
        """
        return [
            await mcp.call_tool("whoami"),
            await mcp.call_tool("list_users"),
            await mcp.call_tool("get_user", {"user_id": user.id}),
            await mcp.call_tool("user_counts"),
        ]

    whoami, *admin_only = drive(api, scenario)

    assert not whoami.is_error
    assert whoami.structured_content is not None
    assert whoami.structured_content["role"] == "user"

    for result in admin_only:
        assert "Admin role required." in error_text(result)


@mark.parametrize("state", ["unknown", "revoked", "expired"])
def test_refused_token_is_a_clear_error(
    admin: UserResponse,
    admin_token: str,
    db: Connection[Any],
    transport: RecordingTransport,
    state: str,
) -> None:
    """
    A token the API refuses is an error that says what to do, after one request: there is nothing
    to refresh and no password to sign in again with.
    """
    if state == "revoked":
        db.execute("UPDATE personal_access_tokens SET revoked_at = now()")
    elif state == "expired":
        db.execute("UPDATE personal_access_tokens SET expires_at = now()")

    token: str = UNKNOWN_TOKEN if state == "unknown" else admin_token
    result: CallToolResult = call(make_api(token, transport), "whoami")

    assert "DUM_API_TOKEN" in error_text(result)
    assert token not in error_text(result)
    assert transport.calls == ["GET /users/me"]


def test_no_secret_in_any_output(
    admin: UserResponse, user: UserResponse, admin_token: str, transport: RecordingTransport
) -> None:
    """
    No tool output, success or error, nor any log line, holds a password, a hash or the token.
    """
    api: ApiClient = make_api(admin_token, transport)
    refused: ApiClient = make_api(UNKNOWN_TOKEN, transport)
    messages: list[str] = []
    sink: int = logger.add(messages.append, level="TRACE")

    async def scenario(mcp: Client) -> list[CallToolResult]:
        """
        Call every tool, plus one failing call.

        Args:
            mcp (Client): The MCP client.

        Returns:
            list[CallToolResult]: The results.
        """
        return [
            await mcp.call_tool("whoami"),
            await mcp.call_tool("list_users"),
            await mcp.call_tool("get_user", {"user_id": user.id}),
            await mcp.call_tool("user_counts"),
            await mcp.call_tool("get_user", {"user_id": "00000000-0000-4000-8000-000000000000"}),
        ]

    try:
        results: list[CallToolResult] = [*drive(api, scenario), call(refused, "whoami")]
    finally:
        logger.remove(sink)

    output: str = dumps([result.model_dump(mode="json") for result in results])

    assert [result.is_error for result in results] == [False] * 4 + [True] * 2
    assert messages

    for secret in (
        admin_token,
        UNKNOWN_TOKEN,
        sha256(admin_token.encode()).hexdigest(),
        ADMIN_PASSWORD,
        USER_PASSWORD,
        "$2b$",
    ):
        assert secret not in output
        assert secret not in "".join(messages)

    for forbidden in ('"password"', "token_hash", "failed_login_attempts"):
        assert forbidden not in output


@mark.parametrize(
    ("handler", "message"),
    [
        (lambda request: Response(500, json={"detail": "psycopg: pool timeout"}), "status 500"),
        (lambda request: Response(418, text="<html>teapot</html>"), "status 418"),
        (lambda request: Response(200, text="<html>login</html>"), "status 200"),
        (lambda request: Response(422, json={"detail": [{"loc": []}]}), "status 422"),
    ],
)
def test_api_errors_become_clean_tool_errors(
    handler: Callable[[Request], Response], message: str
) -> None:
    """
    A server error or an unexpected body gives a generic message, never the API's internals.
    """
    result: CallToolResult = call(make_api(UNKNOWN_TOKEN, MockTransport(handler)), "whoami")

    assert message in error_text(result)
    assert "psycopg" not in error_text(result)
    assert "html" not in error_text(result)


def test_unreachable_api() -> None:
    """
    A network failure says the API cannot be reached, and nothing else.
    """

    def refuse(request: Request) -> Response:
        """
        Fail like a closed port.

        Args:
            request (Request): The outgoing request.

        Raises:
            ConnectError: Always.
        """
        raise ConnectError("connection refused", request=request)

    result: CallToolResult = call(make_api(UNKNOWN_TOKEN, MockTransport(refuse)), "whoami")

    assert error_text(result).endswith(f"Cannot reach the API at {API_URL}.")


@mark.parametrize(
    "url",
    ["http://localhost:8000/", "http://127.0.0.1:8000", "http://[::1]:8000", "https://api.test"],
)
def test_api_url_accepted(url: str) -> None:
    """
    Plain http is accepted for this machine, https for any host.
    """
    assert not check_api_url(url).endswith("/")


@mark.parametrize(
    "url",
    [
        "http://api.example.com",
        "ftp://127.0.0.1",
        "127.0.0.1:8000",
        "",
        "http://[::1",
        "https://[not-an-address]",
        "http://localhost:port",
    ],
)
def test_api_url_refused(url: str) -> None:
    """
    Plain http to another machine, other schemes and a URL that cannot be parsed (a malformed IPv6
    address, a port that is not a number) are refused with the same error, not a traceback.
    """
    with raises(ConfigurationError):
        check_api_url(url)


@fixture()
def clean_env(monkeypatch: MonkeyPatch) -> MonkeyPatch:
    """
    An environment with no DUM_API_* variable.

    Args:
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

    Returns:
        MonkeyPatch: The same fixture, to set what the test needs.
    """
    for name in ("DUM_API_URL", "DUM_API_TOKEN", "DUM_API_EMAIL", "DUM_API_PASSWORD"):
        monkeypatch.delenv(name, raising=False)

    return monkeypatch


def test_settings_from_env(clean_env: MonkeyPatch) -> None:
    """
    The settings come from the environment, and the token stays out of their repr.
    """
    clean_env.setenv("DUM_API_TOKEN", f" {UNKNOWN_TOKEN} ")

    settings: McpSettings = load_mcp_settings()

    assert settings.api_url == API_URL
    assert settings.token == UNKNOWN_TOKEN
    assert UNKNOWN_TOKEN not in repr(settings)


@mark.parametrize("token", [None, "eyJhbGciOi.secret.jwt", UNKNOWN_TOKEN[:-1], f"{UNKNOWN_TOKEN}é"])
def test_settings_need_a_personal_token(clean_env: MonkeyPatch, token: str | None) -> None:
    """
    The server does not start without a whole personal token, and does not quote what it got.
    """
    if token is not None:
        clean_env.setenv("DUM_API_TOKEN", token)

    with raises(ConfigurationError, match="DUM_API_TOKEN") as error:
        load_mcp_settings()

    assert token is None or token not in str(error.value)


@mark.parametrize(
    "old", [["DUM_API_EMAIL"], ["DUM_API_PASSWORD"], ["DUM_API_EMAIL", "DUM_API_PASSWORD"]]
)
@mark.parametrize("with_token", [False, True])
def test_old_credentials_are_refused(
    clean_env: MonkeyPatch, old: list[str], with_token: bool
) -> None:
    """
    The 3.x variables stop the server with an error that names the new one, even next to a token,
    so no password is left behind in the host's settings.
    """
    for name in old:
        clean_env.setenv(name, "Old@12345")

    if with_token:
        clean_env.setenv("DUM_API_TOKEN", UNKNOWN_TOKEN)

    with raises(ConfigurationError, match="DUM_API_TOKEN") as error:
        load_mcp_settings()

    assert all(name in str(error.value) for name in old)
    assert "Old@12345" not in str(error.value)
