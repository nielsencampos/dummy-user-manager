"""
MCP Server Script

Runs the MCP server over stdio, for an MCP host such as Claude Code or Claude Desktop
to start. It calls the REST API at DUM_API_URL with the personal token in DUM_API_TOKEN.
stdout carries the protocol, so logs go to stderr.

Usage:
    uv run --extra mcp mcp-server
"""

from __future__ import annotations

from logging import WARNING, getLogger
from sys import exit, stderr

from anyio import run
from loguru import logger

from dummy_user_manager.core import ConfigurationError
from dummy_user_manager.mcp_server import (
    ApiClient,
    McpSettings,
    build_server,
    load_mcp_settings,
)


async def _serve(settings: McpSettings) -> None:
    """
    Serve over stdio until the host closes the connection.

    Args:
        settings (McpSettings): The API URL and the personal token.
    """
    api: ApiClient = ApiClient(settings)

    try:
        await build_server(api).run_stdio_async()
    finally:
        await api.aclose()


def main() -> None:
    """
    Read the settings and run the MCP server over stdio.
    """
    logger.remove()
    logger.add(stderr, level="INFO")
    # It logs each URL, and a search has part of a name or an email in it.
    getLogger("httpx2").setLevel(WARNING)

    try:
        settings: McpSettings = load_mcp_settings()
    except ConfigurationError as exception:
        logger.error("{}", exception)
        exit(1)

    run(_serve, settings)


if __name__ == "__main__":
    main()
