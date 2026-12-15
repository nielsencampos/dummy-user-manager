"""
Routes package
"""

from .auth import AUTH_ROUTER
from .invites import INVITES_ROUTER
from .personal_tokens import PERSONAL_TOKENS_ROUTER
from .users import USERS_ROUTER

__all__ = [
    "AUTH_ROUTER",
    "INVITES_ROUTER",
    "PERSONAL_TOKENS_ROUTER",
    "USERS_ROUTER",
]
