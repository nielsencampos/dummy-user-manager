"""
MCP server package

A local, read-only MCP server that talks to the REST API over HTTP. It needs the optional `mcp`
extra (uv run --extra mcp mcp-server).
"""

from __future__ import annotations

from .api_client import ApiClient, ApiError
from .config import McpSettings, check_api_url, load_mcp_settings
from .server import UserCounts, build_server

__all__ = [
    "ApiClient",
    "ApiError",
    "McpSettings",
    "UserCounts",
    "build_server",
    "check_api_url",
    "load_mcp_settings",
]
