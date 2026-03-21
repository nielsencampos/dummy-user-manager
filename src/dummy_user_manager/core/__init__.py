"""
Core package
"""

from .exceptions import (
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    UserBlockedError,
    UserEmailNotFoundError,
    UserInactiveError,
    UserNotFoundError,
)

__all__ = [
    "EmailAlreadyExistsError",
    "InvalidCredentialsError",
    "UserBlockedError",
    "UserEmailNotFoundError",
    "UserInactiveError",
    "UserNotFoundError",
]
