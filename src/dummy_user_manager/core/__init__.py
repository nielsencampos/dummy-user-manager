"""
Core package
"""

from .config import (
    AuthSettings,
    BreachCheckMode,
    admin_from_env,
    load_auth_settings,
    load_breach_check_mode,
    load_database_url,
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
    "UserBlockedError",
    "UserEmailNotFoundError",
    "UserInactiveError",
    "UserNotFoundError",
    "admin_from_env",
    "load_auth_settings",
    "load_breach_check_mode",
    "load_database_url",
]
