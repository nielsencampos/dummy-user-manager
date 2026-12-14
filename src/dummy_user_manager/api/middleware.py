"""
API Middleware

Adds security headers to every HTTP response.
"""

from __future__ import annotations

from typing import Final

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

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


class SecurityHeadersMiddleware:
    """
    Pure ASGI middleware that adds security headers to every HTTP response.

    Every response gets `X-Content-Type-Options`, `X-Frame-Options` and `Referrer-Policy`;
    non-HTML responses also get a `Content-Security-Policy` that allows nothing; responses under
    `/auth/` and `/users` get `Cache-Control: no-store`. HSTS is left to the TLS layer (ingress or
    reverse proxy), since the app itself serves plain HTTP.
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

        async def send_with_headers(message: Message) -> None:
            """
            Add the security headers to the response start message, then send it.

            Args:
                message (Message): The ASGI message to send.
            """
            if message["type"] == "http.response.start":
                headers: MutableHeaders = MutableHeaders(scope=message)

                for name, value in SECURITY_HEADERS.items():
                    headers.setdefault(name, value)

                if not headers.get("content-type", "").startswith("text/html"):
                    headers.setdefault("Content-Security-Policy", API_CONTENT_SECURITY_POLICY)

                if path.startswith(NO_STORE_PREFIXES):
                    headers["Cache-Control"] = "no-store"

            await send(message)

        await self.app(scope, receive, send_with_headers)
