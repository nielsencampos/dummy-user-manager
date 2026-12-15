"""
Clients package
"""

from .pwned_passwords import PwnedPasswordsClient, default_user_agent

__all__ = [
    "PwnedPasswordsClient",
    "default_user_agent",
]
