"""
Custom Exceptions

Domain-level exceptions raised by the service and repository layers.
"""

from __future__ import annotations


class UserNotFoundError(Exception):
    """
    Raised when a user with the given ID does not exist.
    """

    def __init__(self, user_id: str) -> None:
        """
        Initialize UserNotFoundError with the missing user ID.

        Args:
            user_id: The UUID that was not found in the database.
        """
        self.user_id: str = user_id

        super().__init__(f"User with id {user_id} not found.")


class EmailAlreadyExistsError(Exception):
    """
    Raised when a user attempts to register or update to an email already in use.
    """

    def __init__(self, email: str) -> None:
        """
        Initialize EmailAlreadyExistsError with the conflicting email.

        Args:
            email: The email address that is already registered.
        """
        self.email: str = email

        super().__init__(f"Email '{email}' is already in use.")
