"""
MCP Server Tests

The read-only MCP server, driven by the SDK's in-process client. Its HTTP calls go to the app
through an ASGI transport, on the same test database as the other tests, so no network is
used: each tool, the refresh on a 401, a sign-in that is refused, a non-admin account, clean API
errors, and that no password, hash or token appears in what a tool returns.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from json import dumps
from typing import Any, Final

from anyio import run
from fastapi.testclient import TestClient
from httpx2 import ASGITransport, AsyncBaseTransport, ConnectError, MockTransport, Request, Response
from mcp import Client
from mcp.types import CallToolResult
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.core import ConfigurationError
from dummy_user_manager.main import app
from dummy_user_manager.mcp_server import (
    ApiClient,
    McpSettings,
    build_server,
    check_api_url,
    load_mcp_settings,
)
from dummy_user_manager.mcp_server import server as server_module
from dummy_user_manager.repositories import UserRepository
from dummy_user_manager.schemas import UserCreate, UserResponse
from dummy_user_manager.services import UserService

from .conftest import ADMIN_PASSWORD, USER_PASSWORD

API_URL: Final[str] = "http://127.0.0.1:8000"
USER_FIELDS: Final[set[str]] = set(UserResponse.model_fields)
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


def make_api(email: str, password: str, transport: AsyncBaseTransport) -> ApiClient:
    """
    Build an API client for the given account and transport.

    Args:
        email (str): The account's email.
        password (str): The account's password.
        transport (AsyncBaseTransport): Where the requests go.

    Returns:
        ApiClient: The client.
    """
    return ApiClient(McpSettings(api_url=API_URL, email=email, password=password), transport)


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


def test_tools_are_listed_read_only(transport: RecordingTransport) -> None:
    """
    The four tools are listed, each marked read-only and not destructive.
    """
    api: ApiClient = make_api("admin@example.com", ADMIN_PASSWORD, transport)
    tools: list[Any] = drive(api, lambda mcp: mcp.list_tools()).tools

    assert {tool.name for tool in tools} == TOOLS

    for tool in tools:
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.output_schema is not None


def test_whoami(admin: UserResponse, transport: RecordingTransport) -> None:
    """
    whoami returns the signed-in account as structured content, without its password.
    """
    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, transport), "whoami"
    )

    assert not result.is_error
    assert result.structured_content is not None
    assert set(result.structured_content) == USER_FIELDS
    assert result.structured_content["id"] == admin.id
    assert result.structured_content["role"] == "admin"


def test_list_users_with_filters(
    admin: UserResponse, user: UserResponse, transport: RecordingTransport
) -> None:
    """
    list_users passes the filters on and returns the page with its total.
    """
    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, transport),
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
    admin: UserResponse, transport: RecordingTransport, arguments: dict[str, Any]
) -> None:
    """
    Arguments outside the limits fail before any request reaches the API.
    """
    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, transport), "list_users", arguments
    )

    assert result.is_error
    assert transport.calls == []


def test_get_user(admin: UserResponse, user: UserResponse, transport: RecordingTransport) -> None:
    """
    get_user returns one user by id.
    """
    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, transport), "get_user", {"user_id": user.id}
    )

    assert not result.is_error
    assert result.structured_content is not None
    assert result.structured_content["email"] == "bia@example.com"
    assert set(result.structured_content) == USER_FIELDS


def test_get_user_not_found(admin: UserResponse, transport: RecordingTransport) -> None:
    """
    An unknown id becomes a tool error with the API's message.
    """
    missing: str = "00000000-0000-4000-8000-000000000000"
    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, transport),
        "get_user",
        {"user_id": missing},
    )

    assert missing in error_text(result)
    assert "not found" in error_text(result).lower()


@mark.parametrize("user_id", ["../auth/token", "not-a-uuid", "me"])
def test_get_user_rejects_what_is_not_a_uuid(
    admin: UserResponse, transport: RecordingTransport, user_id: str
) -> None:
    """
    An id that is not a UUID never becomes a path, so it cannot reach another route.
    """
    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, transport),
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

    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, transport), "user_counts"
    )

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


def test_non_admin_gets_only_whoami(user: UserResponse, transport: RecordingTransport) -> None:
    """
    A user-role account can call whoami; the admin tools return a clean permission error.
    """
    api: ApiClient = make_api("bia@example.com", USER_PASSWORD, transport)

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


def test_expired_access_token_is_refreshed(
    admin: UserResponse, transport: RecordingTransport
) -> None:
    """
    On a 401 the client refreshes the pair once and retries, without signing in again.
    """
    api: ApiClient = make_api("admin@example.com", ADMIN_PASSWORD, transport)

    async def scenario(mcp: Client) -> CallToolResult:
        """
        Sign in, spoil the access token, then call again.

        Args:
            mcp (Client): The MCP client.

        Returns:
            CallToolResult: The second call's result.
        """
        await mcp.call_tool("whoami")
        api._access_token = "expired"  # pyright: ignore[reportPrivateUsage]

        return await mcp.call_tool("whoami")

    result: CallToolResult = drive(api, scenario)

    assert not result.is_error
    assert transport.calls == [
        "POST /auth/token",
        "GET /users/me",
        "GET /users/me",
        "POST /auth/refresh",
        "GET /users/me",
        "POST /auth/logout",
    ]


def test_failed_refresh_signs_in_again(admin: UserResponse, transport: RecordingTransport) -> None:
    """
    When the refresh token is refused too, the client signs in again once.
    """
    api: ApiClient = make_api("admin@example.com", ADMIN_PASSWORD, transport)

    async def scenario(mcp: Client) -> CallToolResult:
        """
        Sign in, spoil both tokens, then call again.

        Args:
            mcp (Client): The MCP client.

        Returns:
            CallToolResult: The second call's result.
        """
        await mcp.call_tool("whoami")
        api._access_token = "expired"  # pyright: ignore[reportPrivateUsage]
        api._refresh_token = "revoked"  # pyright: ignore[reportPrivateUsage]

        return await mcp.call_tool("whoami")

    result: CallToolResult = drive(api, scenario)

    assert not result.is_error
    assert transport.calls.count("POST /auth/token") == 2
    assert transport.calls.count("POST /auth/refresh") == 1


def test_refused_sign_in_is_not_retried(admin: UserResponse, transport: RecordingTransport) -> None:
    """
    A wrong password fails cleanly and is not sent again, so it cannot lock the account.
    """
    api: ApiClient = make_api("admin@example.com", "Wrong@1234", transport)

    async def scenario(mcp: Client) -> list[CallToolResult]:
        """
        Call a tool three times.

        Args:
            mcp (Client): The MCP client.

        Returns:
            list[CallToolResult]: The results.
        """
        return [await mcp.call_tool("whoami") for _ in range(3)]

    results: list[CallToolResult] = drive(api, scenario)

    assert "restart the MCP server" not in error_text(results[0])  # the API's own message
    assert "restart the MCP server" in error_text(results[1])
    assert transport.calls == ["POST /auth/token"]


def test_no_secret_in_any_output(
    admin: UserResponse, user: UserResponse, transport: RecordingTransport
) -> None:
    """
    No tool output, success or error, holds a password, a hash or a token.
    """
    api: ApiClient = make_api("admin@example.com", ADMIN_PASSWORD, transport)
    seen: dict[str, str] = {}

    async def scenario(mcp: Client) -> list[CallToolResult]:
        """
        Call every tool, plus one failing call, and keep the tokens in use.

        Args:
            mcp (Client): The MCP client.

        Returns:
            list[CallToolResult]: The results.
        """
        results: list[CallToolResult] = [
            await mcp.call_tool("whoami"),
            await mcp.call_tool("list_users"),
            await mcp.call_tool("get_user", {"user_id": user.id}),
            await mcp.call_tool("user_counts"),
            await mcp.call_tool("get_user", {"user_id": "00000000-0000-4000-8000-000000000000"}),
        ]
        seen["access"] = api._access_token or ""  # pyright: ignore[reportPrivateUsage]
        seen["refresh"] = api._refresh_token or ""  # pyright: ignore[reportPrivateUsage]

        return results

    results: list[CallToolResult] = drive(api, scenario)
    output: str = dumps([result.model_dump(mode="json") for result in results])

    assert seen["access"] and seen["refresh"]

    for secret in (seen["access"], seen["refresh"], ADMIN_PASSWORD, USER_PASSWORD, "$2b$"):
        assert secret not in output

    for forbidden in ('"password"', "access_token", "refresh_token", "failed_login_attempts"):
        assert forbidden not in output


@mark.parametrize(
    ("handler", "message"),
    [
        (lambda request: Response(500, json={"detail": "psycopg: pool timeout"}), "status 500"),
        (lambda request: Response(418, text="<html>teapot</html>"), "status 418"),
    ],
)
def test_api_errors_become_clean_tool_errors(
    handler: Callable[[Request], Response], message: str
) -> None:
    """
    A server error or an unexpected body gives a generic message, never the API's internals.
    """
    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, MockTransport(handler)), "whoami"
    )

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

    result: CallToolResult = call(
        make_api("admin@example.com", ADMIN_PASSWORD, MockTransport(refuse)), "whoami"
    )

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


def test_settings_from_env(monkeypatch: MonkeyPatch) -> None:
    """
    The settings come from the environment, and the password stays out of their repr.
    """
    monkeypatch.delenv("DUM_API_URL", raising=False)
    monkeypatch.setenv("DUM_API_EMAIL", "mcp@example.com")
    monkeypatch.setenv("DUM_API_PASSWORD", ADMIN_PASSWORD)

    settings: McpSettings = load_mcp_settings()

    assert settings.api_url == API_URL
    assert settings.email == "mcp@example.com"
    assert ADMIN_PASSWORD not in repr(settings)


def test_settings_need_the_credentials(monkeypatch: MonkeyPatch) -> None:
    """
    The server does not start without an email and a password.
    """
    monkeypatch.setenv("DUM_API_EMAIL", "mcp@example.com")
    monkeypatch.delenv("DUM_API_PASSWORD", raising=False)

    with raises(ConfigurationError):
        load_mcp_settings()
