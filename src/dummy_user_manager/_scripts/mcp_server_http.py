"""
MCP HTTP Service Script

Runs the MCP server as a service, over HTTP, next to the API. Each client sends its own personal
token, and the service passes it on to the API at DUM_API_URL.

Usage:
    uv run --extra mcp mcp-server-http
"""

from __future__ import annotations

import sys
from logging import WARNING, getLogger
from sys import exit as sys_exit
from typing import Final

from anyio import run
from loguru import logger
from uvicorn import Config, Server

from dummy_user_manager.core import ConfigurationError, load_log_level
from dummy_user_manager.mcp_server import (
    CallerApiClient,
    ServiceSettings,
    build_http_app,
    load_service_settings,
)

from .serve import MAX_HEADER_BYTES

# How long a stop waits for the requests in progress; Kubernetes kills a pod after 30 seconds.
SHUTDOWN_SECONDS: Final[int] = 20


async def _serve(settings: ServiceSettings, log_level: str) -> None:
    """
    Serve over HTTP until a signal, then let the requests in progress finish.

    Args:
        settings (ServiceSettings): The service's settings.
        log_level (str): The level of uvicorn's log.
    """
    api: CallerApiClient = CallerApiClient(settings.api_url)

    try:
        await Server(
            Config(
                build_http_app(settings, api),
                host=settings.host,
                port=settings.port,
                log_level=log_level.lower(),
                access_log=False,  # it has the whole URL, where someone may put a token by mistake
                server_header=False,
                ws="none",
                timeout_graceful_shutdown=SHUTDOWN_SECONDS,
                http="h11",  # the only parser with a limit of the headers, the same as the API's
                h11_max_incomplete_event_size=MAX_HEADER_BYTES,
            )
        ).serve()
    finally:
        await api.aclose()


def main() -> None:
    """
    Read the settings and run the MCP server over HTTP.
    """
    logger.remove()

    try:
        log_level: str = load_log_level()
        settings: ServiceSettings = load_service_settings()
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)
        sys_exit(1)

    # diagnose would print the variables of a traceback, a token among them.
    logger.add(sys.stderr, level=log_level, diagnose=False)
    # It logs each URL, and a search has part of a name or an email in it.
    getLogger("httpx2").setLevel(WARNING)
    # One line per request, about a session that does not exist.
    getLogger("mcp").setLevel(WARNING)

    run(_serve, settings, log_level)


if __name__ == "__main__":
    main()
