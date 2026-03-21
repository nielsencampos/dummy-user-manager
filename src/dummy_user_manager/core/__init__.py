"""
Core package
"""

from .exceptions import (
    EmailAlreadyExistsError,
    UserNotFoundError,
)

__all__ = [
    "EmailAlreadyExistsError",
    "UserNotFoundError",
]
