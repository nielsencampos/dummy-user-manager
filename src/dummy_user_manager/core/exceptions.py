"""
Custom Exceptions

Domain-level exceptions raised by the service and repository layers.
"""

from __future__ import annotations


class BreachCheckUnavailableError(Exception):
    """
    Raised when the breached password check cannot get an answer (network error, timeout or a
    status other than 200). The service then lets the password through.
    """

    def __init__(self, reason: str) -> None:
        """
        Initialize BreachCheckUnavailableError with the reason, kept for the log.

        Args:
            reason (str): Why there is no answer, such as the exception class or the status
                code; never the password, its hash or the prefix sent.
        """
        self.reason: str = reason

        super().__init__(f"Breached password check unavailable: {reason}.")


class BreachedPasswordError(Exception):
    """
    Raised when a new password appears in a known data breach.
    """

    def __init__(self) -> None:
        """
        Initialize BreachedPasswordError.
        """
        super().__init__(
            "This password has appeared in a data breach and cannot be used; choose another one."
        )


class ConfigurationError(Exception):
    """
    Raised when a required setting is missing or invalid at startup.
    """

    def __init__(self, message: str) -> None:
        """
        Initialize ConfigurationError with a message that says how to fix the setting.

        Args:
            message (str): What is wrong and how to fix it.
        """
        super().__init__(message)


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


class IncorrectPasswordError(Exception):
    """
    Raised when the current password given to change a password does not match.
    """

    def __init__(self) -> None:
        """
        Initialize IncorrectPasswordError.
        """
        super().__init__("Current password is incorrect.")


class InvalidCredentialsError(Exception):
    """
    Raised when email or password does not match any active user.
    """

    def __init__(self) -> None:
        """
        Initialize InvalidCredentialsError.
        """
        super().__init__("Invalid credentials.")


class InvalidTokenError(Exception):
    """
    Raised when an access or refresh token is missing, malformed, expired, revoked or of the
    wrong type.
    """

    def __init__(self, reason: str) -> None:
        """
        Initialize InvalidTokenError with the reason, kept for the logs.

        Args:
            reason (str): Why the token was rejected; not sent to the client.
        """
        self.reason: str = reason

        super().__init__("Invalid or expired token.")


class LastAdminError(Exception):
    """
    Raised when an action would leave the system without a usable admin: active and not blocked.
    """

    def __init__(self, user_id: str) -> None:
        """
        Initialize LastAdminError with the admin's user ID.

        Args:
            user_id (str): The UUID of the last usable admin.
        """
        self.user_id: str = user_id

        super().__init__(f"User with id {user_id} is the last admin who can log in.")


class UserBlockedError(Exception):
    """
    Raised when a login attempt is made against a blocked user account.
    """

    def __init__(self, user_id: str) -> None:
        """
        Initialize UserBlockedError with the blocked user ID.

        Args:
            user_id (str): The UUID of the blocked user, kept for the log. The message leaves it
                out, so a failed login does not reveal the account's id.
        """
        self.user_id: str = user_id

        super().__init__("User is blocked.")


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
            user_id (str): The UUID of the inactive user, kept for the log. The message leaves it
                out, so a failed login does not reveal the account's id.
        """
        self.user_id: str = user_id

        super().__init__("User is inactive.")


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
