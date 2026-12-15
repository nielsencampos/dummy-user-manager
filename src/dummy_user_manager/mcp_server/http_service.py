"""
HTTP Service

The MCP server as a service for several people, over the protocol's Streamable HTTP transport. It
has no token of its own and keeps nothing between requests: each one brings the caller's personal
token, which goes on to the API. So any replica can answer any request, and no caller can reach
another.

A request passes, in order: the time limit, the token (401), the method (405), the size of the body
(413), the Host and Origin headers (421 and 403), and then the tools. TLS and the rate limit
belong to the ingress.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from hashlib import sha256
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Final

from anyio import move_on_after
from httpx2 import AsyncBaseTransport
from loguru import logger
from mcp.server.auth.middleware.auth_context import AuthContextMiddleware, get_access_token
from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend, RequireAuthMiddleware
from mcp.server.auth.provider import AccessToken
from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dummy_user_manager.schemas import PERSONAL_TOKEN_PATTERN

from .api_client import MAYBE_CHANGED, ApiClient, ApiError
from .config import McpSettings, ServiceSettings
from .server import UserManagerServer, build_server

MCP_PATH: Final[str] = "/mcp"
HEALTH_PATH: Final[str] = "/health"
# The longest argument is an email; a question that comes back sealed takes a few KiB.
MAX_BODY_BYTES: Final[int] = 64 * 1024
# From the first byte of a request to the last of its answer. One call to the API has 10 seconds.
REQUEST_SECONDS: Final[float] = 60.0
LOCAL_NAMES: Final[tuple[str, ...]] = ("127.0.0.1", "localhost", "[::1]")


class CallerApiClient(ApiClient):
    """
    Sends requests to the REST API with the token of whoever made the current MCP request.

    The connections to the API are shared, and nothing else is: the token is read for each
    request, and a cookie set by something in front of the API is never kept.
    """

    token_refused: str = (
        "The API refused your personal token: it is unknown, expired or revoked. Create another "
        "one, set it in your MCP host's configuration for this server and connect again."
    )

    def __init__(self, api_url: str, transport: AsyncBaseTransport | None = None) -> None:
        """
        Initialize the client. Nothing is sent until the first request.

        Args:
            api_url (str): Base URL of the REST API.
            transport (AsyncBaseTransport | None): A custom transport, for tests.
        """
        super().__init__(McpSettings(api_url=api_url, token=""), transport)

        self._http.cookies = CookieJar(DefaultCookiePolicy(allowed_domains=[]))

    def token(self) -> str:
        """
        Return the token of the current MCP request.

        Returns:
            str: The token.

        Raises:
            ApiError: If there is no request, or it has no token. It never falls back to another.
        """
        caller: AccessToken | None = get_access_token()

        if caller is None:
            raise ApiError(401, self.token_refused)

        return caller.token

    def unreachable(self) -> str:
        """
        Say that the API did not answer, without its address: callers have no use for it.

        Returns:
            str: The message.
        """
        return "Cannot reach the API."


class PersonalTokenVerifier:
    """
    Accepts whatever has the format of a personal token. Only the API knows if it is a real one.
    """

    async def verify_token(self, token: str) -> AccessToken | None:
        """
        Identify the caller by their token.

        Args:
            token (str): The bearer token.

        Returns:
            AccessToken | None: The token, with its hash as the identity that a question is bound
                to; None when it is not a personal token, such as a JWT.
        """
        if not PERSONAL_TOKEN_PATTERN.fullmatch(token):
            return None

        return AccessToken(token=token, client_id=sha256(token.encode()).hexdigest(), scopes=[])


class PostOnlyMiddleware:
    """
    Answers 405 to anything but a POST: a GET would hold a stream open for messages that never
    come, and a DELETE would end a session that does not exist.
    """

    def __init__(self, app: ASGIApp) -> None:
        """
        Initialize the middleware.

        Args:
            app (ASGIApp): The application it protects.
        """
        self._app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """
        Pass a POST on and refuse the rest.

        Args:
            scope (Scope): The connection's scope.
            receive (Receive): Receives the request.
            send (Send): Sends the response.
        """
        if scope["method"] != "POST":
            await Response(status_code=405, headers={"Allow": "POST"})(scope, receive, send)
            return

        await self._app(scope, receive, send)


class TimeLimitMiddleware:
    """
    Ends a request that takes too long, whether it is slow to arrive or to be answered.
    """

    def __init__(self, app: ASGIApp) -> None:
        """
        Initialize the middleware.

        Args:
            app (ASGIApp): The application it protects.
        """
        self._app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """
        Run the request under the time limit, and answer 504 if it passes.

        Args:
            scope (Scope): The connection's scope.
            receive (Receive): Receives the request.
            send (Send): Sends the response.
        """
        started: bool = False

        async def watch(message: Message) -> None:
            """
            Note that the answer started: after that, all that is left is to cut it.

            Args:
                message (Message): A part of the response.
            """
            nonlocal started
            started = True
            await send(message)

        with move_on_after(REQUEST_SECONDS) as limit:
            await self._app(scope, receive, watch)

        if limit.cancelled_caught:
            logger.warning("MCP request cut by the time limit — seconds={}.", REQUEST_SECONDS)

            if not started:
                await JSONResponse(
                    {"error": f"The request took too long. {MAYBE_CHANGED}"}, status_code=504
                )(scope, receive, send)


async def health(_: Request) -> JSONResponse:
    """
    Say that the process is up. It does not ask the API: if it did, an API that is down would
    take every replica of this service with it.

    Args:
        _ (Request): The request.

    Returns:
        JSONResponse: The status.
    """
    return JSONResponse({"status": "ok"})


def transport_security(allowed_hosts: tuple[str, ...]) -> TransportSecuritySettings:
    """
    Build the checks against DNS rebinding: this machine and the public names, and nothing else.

    Args:
        allowed_hosts (tuple[str, ...]): The public names, each with a port or with none.

    Returns:
        TransportSecuritySettings: The Host headers accepted, and the Origin ones from a browser.
    """
    names: list[str] = []

    for host in allowed_hosts:
        names.extend([host] if ":" in host else [host, f"{host}:*"])

    local: list[str] = [name for host in LOCAL_NAMES for name in (host, f"{host}:*")]

    return TransportSecuritySettings(
        allowed_hosts=[*local, *names],
        allowed_origins=[
            *(f"http://{name}" for name in local),
            *(f"https://{name}" for name in names),
        ],
    )


def build_http_app(settings: ServiceSettings, api: CallerApiClient) -> Starlette:
    """
    Build the service: the MCP endpoint, behind its checks, and the health check.

    Args:
        settings (ServiceSettings): The service's settings.
        api (CallerApiClient): The client the tools call the REST API with.

    Returns:
        Starlette: The ASGI application.
    """
    server: UserManagerServer = build_server(api, settings.state_key)
    protocol: Starlette = server.streamable_http_app(
        streamable_http_path=MCP_PATH,
        stateless_http=True,
        # One plain answer per request. A stream would already have said 200 when the time limit
        # passes, and the SDK ends it, empty, as soon as the process is told to stop.
        json_response=True,
        max_request_body_size=MAX_BODY_BYTES,
        transport_security=transport_security(settings.allowed_hosts),
    )
    guarded: ASGIApp = RequireAuthMiddleware(PostOnlyMiddleware(protocol), required_scopes=[])
    guarded = AuthenticationMiddleware(
        AuthContextMiddleware(guarded), backend=BearerAuthBackend(PersonalTokenVerifier())
    )

    @asynccontextmanager
    async def lifespan(_: Starlette) -> AsyncIterator[None]:
        """
        Run the protocol's own lifespan: a mounted application does not get one.

        Args:
            _ (Starlette): The service.

        Yields:
            None: While the service runs.
        """
        async with protocol.router.lifespan_context(protocol):
            yield

    return Starlette(
        routes=[
            Route(HEALTH_PATH, health, methods=["GET"]),
            Mount("/", TimeLimitMiddleware(guarded)),
        ],
        lifespan=lifespan,
    )
