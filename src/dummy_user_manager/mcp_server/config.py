"""
MCP Server Configuration

Settings of the local MCP server, read from environment variables: where the REST API is and
which account the server signs in with.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from os import getenv
from typing import Final
from urllib.parse import SplitResult, urlsplit

from dummy_user_manager.core import ConfigurationError

DEFAULT_API_URL: Final[str] = "http://127.0.0.1:8000"
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})


@dataclass(frozen=True)
class McpSettings:
    """
    Settings of the MCP server.

    Attributes:
        api_url (str): Base URL of the REST API, without a trailing slash.
        email (str): Email of the account the server signs in with.
        password (str): Password of that account. Hidden from repr, so it never reaches a log.
    """

    api_url: str
    email: str
    password: str = field(repr=False)


def check_api_url(url: str) -> str:
    """
    Accept an http(s) URL, and plain http only for this machine.

    The password travels in the login request, so a remote API must be reached over HTTPS.

    Args:
        url (str): The raw API URL.

    Returns:
        str: The URL without a trailing slash.

    Raises:
        ConfigurationError: If the URL is not http(s), or is plain http to another machine.
    """
    invalid: ConfigurationError = ConfigurationError(
        f"DUM_API_URL must be an http(s) URL, got '{url}'."
    )

    try:
        parts: SplitResult = urlsplit(url.strip())
        _ = parts.port  # checked only when read
    except ValueError:  # a malformed IPv6 address or port
        raise invalid from None

    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise invalid

    if parts.scheme == "http" and parts.hostname not in LOOPBACK_HOSTS:
        raise ConfigurationError(
            "DUM_API_URL must use https unless the API runs on this machine "
            "(localhost, 127.0.0.1 or ::1)."
        )

    return url.strip().rstrip("/")


def load_mcp_settings() -> McpSettings:
    """
    Read the MCP server settings from the environment.

    Returns:
        McpSettings: The validated settings.

    Raises:
        ConfigurationError: If the URL is invalid or the email or password is missing.
    """
    email: str = getenv("DUM_API_EMAIL", "").strip()
    password: str = getenv("DUM_API_PASSWORD", "")

    if not email or not password:
        raise ConfigurationError(
            "DUM_API_EMAIL and DUM_API_PASSWORD must be set to the account the MCP server "
            "signs in with (a dedicated one is recommended)."
        )

    return McpSettings(
        api_url=check_api_url(getenv("DUM_API_URL", DEFAULT_API_URL)),
        email=email,
        password=password,
    )
