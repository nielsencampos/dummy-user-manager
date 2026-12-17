"""
Configuration

Settings read from environment variables: the database URL, the server's port, the token signing key
and lifetimes, the login lockout, the breached password check mode, and the optional first admin.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from os import getenv
from pathlib import Path
from re import search
from typing import Final
from urllib.parse import SplitResult, unquote, urlsplit

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict

from .exceptions import ConfigurationError

MIN_SECRET_KEY_LENGTH: Final[int] = 32
MYSQL_SCHEME: Final[str] = "mysql://"
DATABASE_URL_SCHEMES: Final[tuple[str, ...]] = ("postgresql://", "postgres://", MYSQL_SCHEME)
MYSQL_PORT: Final[int] = 3306
ADMIN_VARIABLES: Final[tuple[str, ...]] = ("ADMIN_NAME", "ADMIN_EMAIL", "ADMIN_PASSWORD")
LOG_LEVELS: Final[tuple[str, ...]] = ("DEBUG", "INFO", "WARNING")
DEFAULT_LOG_LEVEL: Final[str] = "INFO"
MAX_PORT: Final[int] = 65535
# A hundred years: above what anybody means, and below where a date no longer exists, which would
# be a 500 at every login.
MAX_TOKEN_DAYS: Final[int] = 36_500
MAX_TOKEN_MINUTES: Final[int] = MAX_TOKEN_DAYS * 24 * 60
MAX_LOGIN_ATTEMPTS_LIMIT: Final[int] = 2_147_483_647  # what the column of the count holds


class BreachCheckMode(StrEnum):
    """
    What happens when a new password appears in a known data breach.

    Attributes:
        OFF: No check; nothing leaves the process.
        WARN: Check, and only log a warning when the password is breached.
        ENFORCE: Check, and refuse a breached password.
    """

    OFF = "off"
    WARN = "warn"
    ENFORCE = "enforce"


@dataclass(frozen=True)
class AuthSettings:
    """
    Settings for signing and expiring tokens.

    Attributes:
        secret_key (str): Key used to sign access tokens (HS256).
        access_token_minutes (int): Lifetime of an access token, in minutes.
        refresh_token_days (int): Lifetime of a refresh token, in days.
    """

    secret_key: str
    access_token_minutes: int
    refresh_token_days: int


@dataclass(frozen=True)
class MySQLAddress:
    """
    The parts of a MySQL URL. The password is left out of the repr.

    Attributes:
        host (str): The server's name or address.
        port (int): The server's port.
        user (str): The user.
        password (str): The password.
        database (str): The database.
    """

    host: str
    port: int
    user: str
    password: str = field(repr=False)
    database: str


def _positive_int(name: str, default: str, maximum: int) -> int:
    """
    Read a positive integer from the environment.

    Args:
        name (str): The environment variable.
        default (str): The value used when the variable is not set.
        maximum (int): The largest value accepted.

    Returns:
        int: The parsed value.

    Raises:
        ConfigurationError: If the value is not a positive integer, or is over the maximum.
    """
    raw: str = getenv(name, default)

    # ASCII digits only: str.isdigit() alone also accepts "²", which int() refuses.
    digits: str = raw.lstrip("0")

    if not (raw.isascii() and raw.isdigit()) or not digits:
        raise ConfigurationError(f"{name} must be a positive integer, got '{raw}'.")

    # The length first: int() refuses a text of more than 4,300 digits with an error of its own.
    if len(digits) > len(str(maximum)) or int(digits) > maximum:
        raise ConfigurationError(f"{name} must be at most {maximum}, got '{raw}'.")

    return int(digits)


def parse_mysql_url(url: str, variable: str = "DATABASE_URL") -> MySQLAddress:
    """
    Read a MySQL URL.

    Args:
        url (str): The URL, as `mysql://user:password@host:port/database`.
        variable (str): The environment variable it came from, for the errors.

    Returns:
        MySQLAddress: Its parts.

    Raises:
        ConfigurationError: If the URL is not valid, or has options. No option is taken, so that
            none is ignored in silence: `?ssl-mode=VERIFY_IDENTITY` would look like it works.
    """
    # Nothing of the URL is quoted in the error: a part read wrong may be the password.
    invalid: ConfigurationError = ConfigurationError(
        f"{variable} is not a valid MySQL URL: it must be "
        "mysql://user:password@host:3306/database, with the special characters of the password "
        "URL-encoded."
    )

    try:
        parts: SplitResult = urlsplit(url)
        address: MySQLAddress = MySQLAddress(
            host=parts.hostname or "",
            port=MYSQL_PORT if parts.port is None else parts.port,
            user=unquote(parts.username or "", errors="strict"),
            password=unquote(parts.password or "", errors="strict"),
            database=unquote(parts.path.removeprefix("/"), errors="strict"),
        )
    except ValueError:
        raise invalid from None

    if (
        not all((address.host, address.port, address.user, address.database))
        or "/" in address.database
        or parts.fragment
        or search(r"%(?![0-9A-Fa-f]{2})", url)
    ):
        raise invalid

    if parts.query:
        raise ConfigurationError(
            f"{variable} takes no options for MySQL: for TLS with the server checked, set "
            "MYSQL_SSL_CA."
        )

    return address


def load_mysql_ca() -> str | None:
    """
    Read MYSQL_SSL_CA, the file with the CA certificate that signed the MySQL server's. PostgreSQL
    has libpq's own variables for this, PGSSLMODE and PGSSLROOTCERT.

    Returns:
        str | None: The path, or None when the variable is not set.

    Raises:
        ConfigurationError: If there is no such file.
    """
    path: str = getenv("MYSQL_SSL_CA", "").strip()

    if not path:
        return None

    if not Path(path).is_file():
        raise ConfigurationError(f"MYSQL_SSL_CA must be a file with a CA certificate: '{path}'.")

    return path


def load_database_url(variable: str = "DATABASE_URL") -> str:
    """
    Read DATABASE_URL, the connection URL, whose scheme also chooses PostgreSQL or MySQL. It
    carries the password, so it is never logged nor put in an error message.

    Args:
        variable (str): Another environment variable to read it from, as migrate-db does.

    Returns:
        str: The URL, as `postgresql://user:password@host:port/database` or with `mysql://`.

    Raises:
        ConfigurationError: If the variable is missing or is not a valid URL for its engine.
    """
    url: str = getenv(variable, "").strip()

    if not url:
        raise ConfigurationError(
            f"{variable} is not set. Set it to postgresql://user:password@host:5432/database "
            "or mysql://user:password@host:3306/database."
        )

    if not url.startswith(DATABASE_URL_SCHEMES):
        raise ConfigurationError(
            f"{variable} must start with postgresql://, postgres:// or mysql://."
        )

    if url.startswith(MYSQL_SCHEME):
        parse_mysql_url(url, variable)
        load_mysql_ca()

        return url

    try:
        conninfo_to_dict(url)
    except ProgrammingError:
        # The driver's message quotes the part it could not read, which may be the password.
        raise ConfigurationError(
            f"{variable} is not a valid PostgreSQL URL: check its options, and URL-encode the "
            "special characters of the password."
        ) from None

    return url


def load_host(name: str = "HOST") -> str:
    """
    Read the address a server listens on: HOST for `uv run serve`.

    `::` means every address, IPv4 and IPv6, as it does for most servers. uvicorn would take it as
    IPv6 only, and a machine with no IPv6 would refuse it. An empty host gives uvicorn both, or the
    one there is.

    Args:
        name (str): The environment variable.

    Returns:
        str: The host for uvicorn; this machine only when the variable is empty or not set.
    """
    host: str = getenv(name) or "127.0.0.1"

    return "" if host == "::" else host


def load_port(name: str = "PORT", default: str = "8000") -> int:
    """
    Read the port a server listens on: PORT for `uv run serve`.

    Args:
        name (str): The environment variable.
        default (str): The port when the variable is not set.

    Returns:
        int: The port.

    Raises:
        ConfigurationError: If the value is not a port number, 1 to 65535.
    """
    return _positive_int(name, default, MAX_PORT)


def load_max_login_attempts() -> int:
    """
    Read MAX_LOGIN_ATTEMPTS, how many wrong passwords in a row block a user.

    Returns:
        int: The limit; 5 when the variable is not set.

    Raises:
        ConfigurationError: If the value is not a positive integer.
    """
    return _positive_int("MAX_LOGIN_ATTEMPTS", "5", MAX_LOGIN_ATTEMPTS_LIMIT)


def load_auth_settings() -> AuthSettings:
    """
    Read the token settings from the environment.

    Returns:
        AuthSettings: The validated settings.

    Raises:
        ConfigurationError: If JWT_SECRET_KEY is missing or too short, or a lifetime is invalid.
    """
    secret_key: str = getenv("JWT_SECRET_KEY", "")

    if len(secret_key) < MIN_SECRET_KEY_LENGTH:
        raise ConfigurationError(
            f"JWT_SECRET_KEY must be set to at least {MIN_SECRET_KEY_LENGTH} characters. "
            'Generate one with: python3 -c "import secrets; print(secrets.token_urlsafe(48))"'
        )

    return AuthSettings(
        secret_key=secret_key,
        access_token_minutes=_positive_int("ACCESS_TOKEN_EXPIRE_MINUTES", "15", MAX_TOKEN_MINUTES),
        refresh_token_days=_positive_int("REFRESH_TOKEN_EXPIRE_DAYS", "7", MAX_TOKEN_DAYS),
    )


def load_breach_check_mode() -> BreachCheckMode:
    """
    Read BREACHED_PASSWORD_CHECK from the environment.

    Returns:
        BreachCheckMode: The mode; `enforce` when the variable is not set.

    Raises:
        ConfigurationError: If the value is not `off`, `warn` or `enforce`.
    """
    raw: str = getenv("BREACHED_PASSWORD_CHECK", BreachCheckMode.ENFORCE.value)

    try:
        return BreachCheckMode(raw.strip().lower())
    except ValueError:
        allowed: str = ", ".join(mode.value for mode in BreachCheckMode)

        raise ConfigurationError(
            f"BREACHED_PASSWORD_CHECK must be one of {allowed}, got '{raw}'."
        ) from None


def check_log_level(value: str) -> str:
    """
    Normalize a logging level: any case, surrounding spaces ignored.

    Args:
        value (str): The level as given, such as `info` or ` Debug `.

    Returns:
        str: The level in uppercase: DEBUG, INFO or WARNING.

    Raises:
        ConfigurationError: If it is not one of those levels.
    """
    level: str = value.strip().upper()

    if level not in LOG_LEVELS:
        raise ConfigurationError(
            f"LOG_LEVEL must be one of {', '.join(LOG_LEVELS)} (any case), got '{value}'."
        )

    return level


def load_log_level() -> str:
    """
    Read LOG_LEVEL from the environment.

    Returns:
        str: The level in uppercase; INFO when the variable is not set.

    Raises:
        ConfigurationError: If the value is not DEBUG, INFO or WARNING, in any case.
    """
    return check_log_level(getenv("LOG_LEVEL", DEFAULT_LOG_LEVEL))


def admin_from_env() -> dict[str, str] | None:
    """
    Read the first admin's name, email and password from the environment.

    Returns:
        dict[str, str] | None: The values keyed by `name`, `email` and `password`, or None
            when none of the ADMIN_* variables is set.

    Raises:
        ConfigurationError: If only some of the ADMIN_* variables are set.
    """
    values: dict[str, str] = {name: getenv(name, "") for name in ADMIN_VARIABLES}
    missing: list[str] = [name for name, value in values.items() if not value]

    if len(missing) == len(ADMIN_VARIABLES):
        return None

    if missing:
        raise ConfigurationError(
            f"Set all of {', '.join(ADMIN_VARIABLES)} to create the first admin; "
            f"missing: {', '.join(missing)}."
        )

    return {
        "name": values["ADMIN_NAME"],
        "email": values["ADMIN_EMAIL"],
        "password": values["ADMIN_PASSWORD"],
    }
