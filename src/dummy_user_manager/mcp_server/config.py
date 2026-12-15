"""
MCP Server Configuration

Settings of the local MCP server, read from environment variables: where the REST API is and
which personal token the server sends.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from os import getenv
from typing import Final
from urllib.parse import SplitResult, urlsplit

from dummy_user_manager.core import ConfigurationError
from dummy_user_manager.schemas import PERSONAL_TOKEN_PATTERN, PERSONAL_TOKEN_PREFIX

DEFAULT_API_URL: Final[str] = "http://127.0.0.1:8000"
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})
# The 3.x credentials: refused, not ignored, so no password stays behind in a host's settings.
OLD_VARIABLES: Final[tuple[str, ...]] = ("DUM_API_EMAIL", "DUM_API_PASSWORD")


@dataclass(frozen=True)
class McpSettings:
    """
    Settings of the MCP server.

    Attributes:
        api_url (str): Base URL of the REST API, without a trailing slash.
        token (str): The personal token. Hidden from repr, so it never reaches a log.
    """

    api_url: str
    token: str = field(repr=False)


def check_api_url(url: str) -> str:
    """
    Accept an http(s) URL, and plain http only for this machine.

    The token travels in every request, so a remote API must be reached over HTTPS.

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
        ConfigurationError: If an old credential variable is still set, the token is missing or
            is not a personal token, or the URL is invalid. The message never quotes the token.
    """
    old: list[str] = [name for name in OLD_VARIABLES if getenv(name)]

    if old:
        raise ConfigurationError(
            f"{' and '.join(old)} no longer sign the MCP server in: remove them and set "
            "DUM_API_TOKEN to a personal token (POST /users/me/tokens)."
        )

    token: str = getenv("DUM_API_TOKEN", "").strip()

    if not PERSONAL_TOKEN_PATTERN.fullmatch(token):
        raise ConfigurationError(
            "DUM_API_TOKEN must be set to a whole personal token, which starts with "
            f"{PERSONAL_TOKEN_PREFIX} (create one with POST /users/me/tokens)."
        )

    return McpSettings(api_url=check_api_url(getenv("DUM_API_URL", DEFAULT_API_URL)), token=token)
