"""
MCP server package

An MCP server that talks to the REST API over HTTP: over stdio for one person (uv run --extra mcp
mcp-server), or as an HTTP service for several (mcp-server-http). It needs the optional `mcp` extra.
"""

from __future__ import annotations

from .api_client import ApiClient, ApiError
from .config import (
    McpSettings,
    ServiceSettings,
    check_api_url,
    load_mcp_settings,
    load_service_settings,
)
from .http_service import CallerApiClient, build_http_app
from .server import UserCounts, build_server

__all__ = [
    "ApiClient",
    "ApiError",
    "CallerApiClient",
    "McpSettings",
    "ServiceSettings",
    "UserCounts",
    "build_http_app",
    "build_server",
    "check_api_url",
    "load_mcp_settings",
    "load_service_settings",
]
