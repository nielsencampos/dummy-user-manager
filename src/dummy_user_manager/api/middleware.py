"""
API Middleware

Adds security headers to every HTTP response, turns an exception nobody expected into a 500, keeps
a redirect on the address the client used, and refuses a body that is too large.
"""

from __future__ import annotations

from typing import Final

from loguru import logger
from starlette.datastructures import URL, Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dummy_user_manager.utils import describe_error, loggable, where

SECURITY_HEADERS: Final[dict[str, str]] = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}
# For JSON only: Swagger UI and ReDoc are HTML pages that load their JS and CSS from a CDN, which
# this policy would block, so HTML responses do not get it.
API_CONTENT_SECURITY_POLICY: Final[str] = "default-src 'none'; frame-ancestors 'none'"
# Responses under these paths carry tokens or personal data: never keep them in a cache.
NO_STORE_PREFIXES: Final[tuple[str, ...]] = ("/auth/", "/users")
# A body is read before its token is checked, so anybody can send one, and JSON takes many times its
# size in memory: five requests of 1 MB at once were enough to kill a pod of 256 MB. The largest
# request of the contract has less than 5 KB.
MAX_BODY_BYTES: Final[int] = 16 * 1024
BODY_TOO_LARGE: Final[str] = "The request body is over 16 KB."


def add_security_headers(headers: MutableHeaders, path: str) -> None:
    """
    Add the security headers to a response's headers.

    Args:
        headers (MutableHeaders): The response's headers, changed in place.
        path (str): The path of the request.
    """
    for name, value in SECURITY_HEADERS.items():
        headers.setdefault(name, value)

    if not headers.get("content-type", "").startswith("text/html"):
        headers.setdefault("Content-Security-Policy", API_CONTENT_SECURITY_POLICY)

    if path.startswith(NO_STORE_PREFIXES):
        headers["Cache-Control"] = "no-store"


def relative_location(scope: Scope) -> str:
    """
    Return where a path with a slash too many goes, with no scheme and no host.

    Starlette writes both, and behind a proxy that ends the TLS the scheme it knows is `http`. The
    client would send the request again in the clear: a login with its password, for one.

    Args:
        scope (Scope): The ASGI connection scope of the request.

    Returns:
        str: The `Location`, which starts with a single slash.
    """
    target: URL = URL(
        scope={
            "path": scope["path"].rstrip("/"),
            "query_string": scope["query_string"],
            "headers": [],
        }
    )

    return RedirectResponse(target).headers["location"]


class SecurityHeadersMiddleware:
    """
    Pure ASGI middleware that adds security headers to every HTTP response.

    Every response gets `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy`;
    non-HTML responses also get a `Content-Security-Policy` that allows nothing; responses under
    `/auth/` and `/users` get `Cache-Control: no-store`. HSTS is left to the TLS layer (ingress or
    reverse proxy), since the app itself serves plain HTTP.

    An exception that gets here is a bug, or a database that failed, and becomes a 500. It goes no
    further: the server would log its message, which may have a row of the database in it.
    """

    def __init__(self, app: ASGIApp) -> None:
        """
        Wrap an ASGI application.

        Args:
            app (ASGIApp): The application to wrap.
        """
        self.app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """
        Handle a request, adding the headers when the response starts.

        Args:
            scope (Scope): The ASGI connection scope.
            receive (Receive): The ASGI receive channel.
            send (Send): The ASGI send channel.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)

            return

        path: str = scope["path"]
        started: bool = False

        async def send_with_headers(message: Message) -> None:
            """
            Add the security headers to the response start message, then send it.

            Args:
                message (Message): The ASGI message to send.
            """
            nonlocal started

            if message["type"] == "http.response.start":
                started = True
                headers: MutableHeaders = MutableHeaders(scope=message)

                add_security_headers(headers, path)

                if "location" in headers:  # only Starlette's redirect of a trailing slash
                    headers["location"] = relative_location(scope)

            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception as exception:
            logger.error(
                "Unexpected error — method='{}', path={}, error='{}', at='{}'.",
                scope["method"],
                loggable(path),
                describe_error(exception),
                where(exception),
            )

            if not started:
                await PlainTextResponse("Internal Server Error", 500)(
                    scope, receive, send_with_headers
                )


class BodyLimitMiddleware:
    """
    Pure ASGI middleware that answers 413 to a body over MAX_BODY_BYTES.

    One that says its size is refused before anything else, whatever the route. One that does not
    (chunked) is refused once too much of it was read. FastAPI's own `max_body_size` is not used: a
    route that does not read the body would run, write what it writes, and only then answer 413.
    """

    def __init__(self, app: ASGIApp) -> None:
        """
        Wrap an ASGI application.

        Args:
            app (ASGIApp): The application to wrap.
        """
        self.app: ASGIApp = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """
        Handle a request, counting its body.

        Args:
            scope (Scope): The ASGI connection scope.
            receive (Receive): The ASGI receive channel.
            send (Send): The ASGI send channel.
        """
        if scope["type"] != "http":
            await self.app(scope, receive, send)

            return

        declared: str = Headers(scope=scope).get("content-length", "")

        if declared.isdecimal() and int(declared) > MAX_BODY_BYTES:
            await JSONResponse({"detail": BODY_TOO_LARGE}, 413)(scope, receive, send)

            return

        received: int = 0

        async def receive_counting() -> Message:
            """
            Receive the next part of the body.

            Returns:
                Message: The ASGI message.

            Raises:
                HTTPException: 413 when the parts so far are too much.
            """
            nonlocal received

            message: Message = await receive()
            received += len(message.get("body", b""))

            if received > MAX_BODY_BYTES:
                raise HTTPException(413, BODY_TOO_LARGE)

            return message

        await self.app(scope, receive_counting, send)
