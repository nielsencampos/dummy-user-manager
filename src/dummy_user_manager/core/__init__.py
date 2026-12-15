"""
Core package
"""

from .config import (
    AuthSettings,
    BreachCheckMode,
    admin_from_env,
    check_log_level,
    load_auth_settings,
    load_breach_check_mode,
    load_database_url,
    load_log_level,
    load_max_login_attempts,
    load_port,
)
from .exceptions import (
    BreachCheckUnavailableError,
    BreachedPasswordError,
    ConfigurationError,
    EmailAlreadyExistsError,
    IncorrectPasswordError,
    InvalidCredentialsError,
    InvalidTokenError,
    LastAdminError,
    PersonalTokenLimitError,
    PersonalTokenNotFoundError,
    UserBlockedError,
    UserEmailNotFoundError,
    UserInactiveError,
    UserNotFoundError,
)

__all__ = [
    "AuthSettings",
    "BreachCheckMode",
    "BreachCheckUnavailableError",
    "BreachedPasswordError",
    "ConfigurationError",
    "EmailAlreadyExistsError",
    "IncorrectPasswordError",
    "InvalidCredentialsError",
    "InvalidTokenError",
    "LastAdminError",
    "PersonalTokenLimitError",
    "PersonalTokenNotFoundError",
    "UserBlockedError",
    "UserEmailNotFoundError",
    "UserInactiveError",
    "UserNotFoundError",
    "admin_from_env",
    "check_log_level",
    "load_auth_settings",
    "load_breach_check_mode",
    "load_database_url",
    "load_log_level",
    "load_max_login_attempts",
    "load_port",
]
