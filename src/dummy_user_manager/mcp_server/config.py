"""
MCP Server Configuration

Settings of the MCP server, read from environment variables: where the REST API is and, over stdio,
which personal token the server sends. The HTTP service has no token: each request brings its own.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network, IPv6Address, IPv6Network, ip_address, ip_network
from os import getenv
from re import Pattern, compile
from typing import Final
from urllib.parse import SplitResult, urlsplit

from dummy_user_manager.core import ConfigurationError, load_port
from dummy_user_manager.schemas import PERSONAL_TOKEN_PATTERN, PERSONAL_TOKEN_PREFIX

DEFAULT_API_URL: Final[str] = "http://127.0.0.1:8000"
LOOPBACK_HOSTS: Final[frozenset[str]] = frozenset({"localhost", "127.0.0.1", "::1"})
# The 3.x credentials: refused, not ignored, so no password stays behind in a host's settings.
OLD_VARIABLES: Final[tuple[str, ...]] = ("DUM_API_EMAIL", "DUM_API_PASSWORD")
MIN_STATE_KEY_LENGTH: Final[int] = 32
# Names that public DNS never answers: one label (a Compose service, a Kubernetes one in the same
# namespace), a Kubernetes service with its namespace, and the domain reserved for private use. A
# name starts with a letter, since a bare number is an IP address to a resolver.
PRIVATE_NAME: Final[Pattern[str]] = compile(
    r"[a-z][a-z0-9_-]*|([a-z0-9_-]+\.)+(svc|svc\.cluster\.local|internal)"
)
# Spelled out: `is_private` also covers the link-local ranges, where clouds keep their metadata.
PRIVATE_NETWORKS: Final[tuple[IPv4Network | IPv6Network, ...]] = tuple(
    ip_network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
)
# The metadata services inside those ranges and names: the caller's token must never go to one.
METADATA_NETWORKS: Final[tuple[IPv6Network, ...]] = (
    IPv6Network("fd00:ec2::/32"),  # AWS
    IPv6Network("fd20:ce::/32"),  # Google Cloud
)
METADATA_NAMES: Final[frozenset[str]] = frozenset(
    {"metadata", "metadata.google.internal", "instance-data", "instance-data.ec2.internal"}
)
PUBLIC_HOST: Final[Pattern[str]] = compile(r"[a-z0-9]([a-z0-9.-]*[a-z0-9])?(:[0-9]{1,5})?")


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


@dataclass(frozen=True)
class ServiceSettings:
    """
    Settings of the MCP server as an HTTP service.

    Attributes:
        api_url (str): Base URL of the REST API, without a trailing slash.
        state_key (str): Seals a question while its answer is awaited. Hidden from repr.
        host (str): The address to listen on.
        port (int): The port to listen on.
        allowed_hosts (tuple[str, ...]): The public names clients reach the service by.
    """

    api_url: str
    state_key: str = field(repr=False)
    host: str
    port: int
    allowed_hosts: tuple[str, ...]


def is_private_host(host: str) -> bool:
    """
    Tell whether a host can only be on a private network, by its name or address alone, and is not
    a cloud's metadata service.

    A name is not resolved: the answer could change right after, and DNS may not be up yet. Whoever
    answers for these names is the network of whoever set the variable.

    Args:
        host (str): The host of a URL, in lowercase.

    Returns:
        bool: Whether it is a private address or a name that public DNS never answers.
    """
    try:
        address: IPv4Address | IPv6Address = ip_address(host)
    except ValueError:
        return PRIVATE_NAME.fullmatch(host) is not None and host not in METADATA_NAMES

    return any(address in network for network in PRIVATE_NETWORKS) and not any(
        address in network for network in METADATA_NETWORKS
    )


def check_api_url(url: str, private_http: bool = False) -> str:
    """
    Accept an http(s) URL, and plain http only for this machine or, when asked, a private network.

    The token travels in every request, so a remote API must be reached over HTTPS.

    Args:
        url (str): The raw API URL.
        private_http (bool): Whether plain http may also go to a private network.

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

    if (
        parts.scheme == "http"
        and parts.hostname not in LOOPBACK_HOSTS
        and not (private_http and is_private_host(parts.hostname))
    ):
        raise ConfigurationError(
            "DUM_API_URL must use https unless the API runs on this machine "
            "(localhost, 127.0.0.1 or ::1)" + (" or on a private network." if private_http else ".")
        )

    return url.strip().rstrip("/")


def _refuse_old_variables() -> None:
    """
    Stop when a 3.x credential variable is still set.

    Raises:
        ConfigurationError: If one is. The message never quotes its value.
    """
    old: list[str] = [name for name in OLD_VARIABLES if getenv(name)]

    if old:
        raise ConfigurationError(
            f"{' and '.join(old)} no longer sign the MCP server in: remove them and set "
            "DUM_API_TOKEN to a personal token (POST /users/me/tokens)."
        )


def load_mcp_settings() -> McpSettings:
    """
    Read the MCP server settings from the environment.

    Returns:
        McpSettings: The validated settings.

    Raises:
        ConfigurationError: If an old credential variable is still set, the token is missing or
            is not a personal token, or the URL is invalid. The message never quotes the token.
    """
    _refuse_old_variables()

    token: str = getenv("DUM_API_TOKEN", "").strip()

    if not PERSONAL_TOKEN_PATTERN.fullmatch(token):
        raise ConfigurationError(
            "DUM_API_TOKEN must be set to a whole personal token, which starts with "
            f"{PERSONAL_TOKEN_PREFIX} (create one with POST /users/me/tokens)."
        )

    return McpSettings(
        api_url=check_api_url(getenv("DUM_API_URL", DEFAULT_API_URL), _load_private_http()),
        token=token,
    )


def _load_private_http() -> bool:
    """
    Read DUM_API_ALLOW_PRIVATE_HTTP, off unless it says `true`. The service needs it to reach the
    API next to it, and the stdio server in a container to reach the one on the machine outside
    (`host.docker.internal`).

    Returns:
        bool: Whether plain http may go to a private network.

    Raises:
        ConfigurationError: If the value is neither true nor false.
    """
    value: str = (getenv("DUM_API_ALLOW_PRIVATE_HTTP") or "false").strip().lower()

    if value not in {"true", "false"}:
        raise ConfigurationError("DUM_API_ALLOW_PRIVATE_HTTP must be true or false.")

    return value == "true"


def _load_allowed_hosts() -> tuple[str, ...]:
    """
    Read DUM_MCP_ALLOWED_HOSTS, the public names of the service, separated by commas.

    Returns:
        tuple[str, ...]: The names in lowercase, each with a port only if it was given one.

    Raises:
        ConfigurationError: If one is not a plain name, such as a URL or a wildcard.
    """
    hosts: list[str] = [
        host.strip().lower() for host in getenv("DUM_MCP_ALLOWED_HOSTS", "").split(",")
    ]

    for host in filter(None, hosts):
        if not PUBLIC_HOST.fullmatch(host):
            raise ConfigurationError(
                "DUM_MCP_ALLOWED_HOSTS must be names separated by commas, such as "
                f"mcp.example.com, with no scheme, path or wildcard, got '{host}'."
            )

    return tuple(filter(None, hosts))


def load_service_settings() -> ServiceSettings:
    """
    Read the settings of the HTTP service from the environment.

    Returns:
        ServiceSettings: The validated settings.

    Raises:
        ConfigurationError: If a value is invalid, the state key is missing or short, or a
            credential is set: with one of its own, the service would lend it to every caller. The
            message never quotes a key or a token.
    """
    _refuse_old_variables()

    if getenv("DUM_API_TOKEN"):
        raise ConfigurationError(
            "DUM_API_TOKEN must not be set for the HTTP service: each client sends its own "
            "personal token. Remove it, or run `mcp-server` (stdio) to use it."
        )

    state_key: str = getenv("DUM_MCP_STATE_KEY", "").strip()

    if len(state_key) < MIN_STATE_KEY_LENGTH:
        raise ConfigurationError(
            f"DUM_MCP_STATE_KEY must be set to a random secret of at least {MIN_STATE_KEY_LENGTH} "
            "characters, the same in every replica."
        )

    return ServiceSettings(
        api_url=check_api_url(getenv("DUM_API_URL") or DEFAULT_API_URL, _load_private_http()),
        state_key=state_key,
        host=getenv("DUM_MCP_HOST") or "127.0.0.1",
        port=load_port("DUM_MCP_PORT", "8001"),
        allowed_hosts=_load_allowed_hosts(),
    )
