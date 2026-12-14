"""
MCP Server Script

Runs the read-only MCP server over stdio, for an MCP host such as Claude Code or Claude Desktop
to start. It signs in to the REST API with DUM_API_EMAIL and DUM_API_PASSWORD at DUM_API_URL.
stdout carries the protocol, so logs go to stderr.

Usage:
    uv run --extra mcp mcp-server
"""

from __future__ import annotations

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
    Serve over stdio until the host closes the connection, then sign out.

    Args:
        settings (McpSettings): The API URL and the account.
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

    try:
        settings: McpSettings = load_mcp_settings()
    except ConfigurationError as exception:
        logger.error("{}", exception)
        exit(1)

    run(_serve, settings)


if __name__ == "__main__":
    main()
