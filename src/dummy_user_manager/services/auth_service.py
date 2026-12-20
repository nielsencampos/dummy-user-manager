"""
Auth Service

Login, token refresh, logout and the check of the current user on every authenticated request.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from dummy_user_manager.core import (
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
)
from dummy_user_manager.schemas import (
    PERSONAL_TOKEN_PREFIX,
    TokenResponse,
    TokenScope,
    UserResponse,
)

from .personal_token_service import PersonalTokenService
from .token_service import TokenService
from .user_service import UserService


@dataclass(frozen=True)
class Identity:
    """
    Who sent a request, and with what.

    Attributes:
        user (UserResponse): The user, read fresh from the database.
        scope (TokenScope | None): The scope of the personal token, or None when the request
            carries an access token, from a login.
    """

    user: UserResponse
    scope: TokenScope | None


class AuthService:
    """
    Authentication flows built on UserService (credentials, lockout), TokenService (access and
    refresh tokens) and PersonalTokenService.
    """

    def __init__(
        self, users: UserService, tokens: TokenService, personal_tokens: PersonalTokenService
    ) -> None:
        """
        Initialize AuthService.

        Args:
            users (UserService): Checks credentials and loads users.
            tokens (TokenService): Issues, checks and revokes tokens.
            personal_tokens (PersonalTokenService): Checks personal tokens.
        """
        self.users: UserService = users
        self.tokens: TokenService = tokens
        self.personal_tokens: PersonalTokenService = personal_tokens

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
        return self.users.login(email, password, self.tokens.start_session)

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
        return self.tokens.rotate_refresh_token(refresh_token, self._allowed_user)

    def logout(self, refresh_token: str) -> None:
        """
        End a refresh token. An unknown one is ignored; one that was already exchanged is a reuse,
        which ends every session of its user.

        Args:
            refresh_token (str): The refresh token.
        """
        self.tokens.revoke_refresh_token(refresh_token)

    def authenticate(self, token: str) -> Identity:
        """
        Return who is behind a bearer token, an access token or a personal one, with the user read
        fresh from the database.

        Args:
            token (str): The token from the Authorization header.

        Returns:
            Identity: The current user, and the scope when the token is a personal one.

        Raises:
            InvalidTokenError: If the token is invalid, expired or revoked, or its user no longer
                exists.
            UserBlockedError: If the user is blocked.
            UserInactiveError: If the user is inactive.
        """
        if not token.startswith(PERSONAL_TOKEN_PREFIX):
            return Identity(self._allowed_user(self.tokens.decode_access_token(token)), None)

        stored: dict[str, Any] = self.personal_tokens.check(token)
        user: UserResponse = self._allowed_user(stored["user_id"])

        self.personal_tokens.record_use(stored)

        return Identity(user, TokenScope(stored["scope"]))
