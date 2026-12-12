"""
Core package
"""

from .config import (
    AuthSettings,
    admin_from_env,
    load_auth_settings,
)
from .exceptions import (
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
]
