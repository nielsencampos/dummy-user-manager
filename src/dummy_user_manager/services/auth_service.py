"""
Auth Service

Login, token refresh, logout and the check of the current user on every authenticated request.
"""

from __future__ import annotations

from loguru import logger

from dummy_user_manager.core import (
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
)
from dummy_user_manager.schemas import TokenResponse, UserResponse

from .token_service import TokenService
from .user_service import UserService


class AuthService:
    """
    Authentication flows built on UserService (credentials, lockout) and TokenService (tokens).
    """

    def __init__(self, users: UserService, tokens: TokenService) -> None:
        """
        Initialize AuthService.

        Args:
            users (UserService): Checks credentials and loads users.
            tokens (TokenService): Issues, checks and revokes tokens.
        """
        self.users: UserService = users
        self.tokens: TokenService = tokens

    def _allowed_user(self, user_id: str) -> UserResponse:
        """
        Load a token's user and check they may still use the API.

        Args:
            user_id (str): The UUID from the token.

        Returns:
            UserResponse: The user.

        Raises:
            InvalidTokenError: If the user no longer exists.
            UserBlockedError: If the user is blocked.
            UserInactiveError: If the user is inactive.
        """
        try:
            user: UserResponse = self.users.get_user(user_id)
        except UserNotFoundError:
            raise InvalidTokenError(f"user '{user_id}' no longer exists") from None

        if user.is_blocked:
            raise UserBlockedError(user.id)

        if not user.is_active:
            raise UserInactiveError(user.id)

        return user

    def login(self, email: str, password: str) -> TokenResponse:
        """
        Check credentials (with the lockout rules) and issue a token pair.

        Args:
            email (str): The user's email.
            password (str): The plain-text password.

        Returns:
            TokenResponse: The access and refresh tokens.

        Raises:
            InvalidCredentialsError: If the email is unknown or the password is wrong.
            UserBlockedError: If the user is blocked.
            UserInactiveError: If the user is inactive.
        """
        user: UserResponse = self.users.login(email, password)

        return self.tokens.issue_pair(user)

    def refresh(self, refresh_token: str) -> TokenResponse:
        """
        Exchange a refresh token for a new pair; the old refresh token stops working.

        Args:
            refresh_token (str): The refresh token.

        Returns:
            TokenResponse: The new access and refresh tokens.

        Raises:
            InvalidTokenError: If the token is unknown, revoked, reused or expired, or its user
                no longer exists.
            UserBlockedError: If the user is blocked.
            UserInactiveError: If the user is inactive.
        """
        user_id: str = self.tokens.consume_refresh_token(refresh_token)
        user: UserResponse = self._allowed_user(user_id)

        logger.info("Tokens refreshed — id='{}'.", user.id)

        return self.tokens.issue_pair(user)

    def logout(self, refresh_token: str) -> None:
        """
        Revoke a refresh token. Unknown or already revoked tokens are ignored.

        Args:
            refresh_token (str): The refresh token.
        """
        self.tokens.revoke_refresh_token(refresh_token)

    def authenticate(self, access_token: str) -> UserResponse:
        """
        Return the user behind an access token, read fresh from the database.

        Args:
            access_token (str): The encoded JWT from the Authorization header.

        Returns:
            UserResponse: The current user.

        Raises:
            InvalidTokenError: If the token is invalid or expired, or its user no longer exists.
            UserBlockedError: If the user is blocked.
            UserInactiveError: If the user is inactive.
        """
        return self._allowed_user(self.tokens.decode_access_token(access_token))
