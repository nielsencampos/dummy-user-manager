"""
Routes package
"""

from .auth import AUTH_ROUTER
from .users import USERS_ROUTER

__all__ = [
    "AUTH_ROUTER",
    "USERS_ROUTER",
]
