"""
Custom Exceptions

Domain-level exceptions raised by the service and repository layers.
"""

from __future__ import annotations


class EmailAlreadyExistsError(Exception):
    """
    Raised when a user attempts to register or update to an email already in use.
    """

    def __init__(self, email: str) -> None:
        """
        Initialize EmailAlreadyExistsError with the conflicting email.

        Args:
            email (str): The email address that is already registered.
        """
        self.email: str = email

        super().__init__(f"Email '{email}' is already in use.")


class InvalidCredentialsError(Exception):
    """
    Raised when email or password does not match any active user.
    """

    def __init__(self) -> None:
        """
        Initialize InvalidCredentialsError.
        """
        super().__init__("Invalid credentials.")


class UserBlockedError(Exception):
    """
    Raised when a login attempt is made against a blocked user account.
    """

    def __init__(self, user_id: str) -> None:
        """
        Initialize UserBlockedError with the blocked user ID.

        Args:
            user_id (str): The UUID of the blocked user.
        """
        self.user_id: str = user_id

        super().__init__(f"User with id {user_id} is blocked.")


class UserEmailNotFoundError(Exception):
    """
    Raised when a user with the given email does not exist.
    """

    def __init__(self, email: str) -> None:
        """
        Initialize UserEmailNotFoundError with the missing email.

        Args:
            email (str): The email address that was not found in the database.
        """
        self.email: str = email

        super().__init__(f"User with email '{email}' not found.")


class UserInactiveError(Exception):
    """
    Raised when a login attempt is made against an inactive user account.
    """

    def __init__(self, user_id: str) -> None:
        """
        Initialize UserInactiveError with the inactive user ID.

        Args:
            user_id (str): The UUID of the inactive user.
        """
        self.user_id: str = user_id

        super().__init__(f"User with id {user_id} is inactive.")


class UserNotFoundError(Exception):
    """
    Raised when a user with the given ID does not exist.
    """

    def __init__(self, user_id: str) -> None:
        """
        Initialize UserNotFoundError with the missing user ID.

        Args:
            user_id (str): The UUID that was not found in the database.
        """
        self.user_id: str = user_id

        super().__init__(f"User with id {user_id} not found.")

