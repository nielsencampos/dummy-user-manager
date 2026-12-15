"""
Token Service

Issues and checks access tokens (JWT, HS256) and refresh tokens (random strings stored as
SHA-256 hashes, rotated on every use).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from typing import Any, Final, NoReturn
from uuid import uuid4

from jwt import InvalidTokenError as JWTError
from jwt import decode, encode
from loguru import logger

from dummy_user_manager.core import (
    AuthSettings,
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
)
from dummy_user_manager.repositories import RefreshTokenRepository
from dummy_user_manager.schemas import TokenResponse, UserResponse

ALGORITHM: Final[str] = "HS256"
ACCESS_TYPE: Final[str] = "access"


def utc_now() -> datetime:
    """
    Return the current time, aware, in UTC (the TIMESTAMPTZ columns come back the same way).

    Returns:
        datetime: The current UTC time.
    """
    return datetime.now(UTC)


def _hash(token: str) -> str:
    """
    Return the SHA-256 hex digest of a refresh token, the only form that is stored.

    Args:
        token (str): The refresh token.

    Returns:
        str: The hex digest.
    """
    return sha256(token.encode()).hexdigest()


class TokenService:
    """
    Issues, checks, rotates and revokes tokens.
    """

    def __init__(
        self,
        settings: AuthSettings,
        repository: RefreshTokenRepository,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        """
        Initialize TokenService.

        Args:
            settings (AuthSettings): The signing key and token lifetimes.
            repository (RefreshTokenRepository): Storage for refresh token hashes.
            now (Callable[[], datetime]): Clock returning aware UTC time; tests replace it.
        """
        self.settings: AuthSettings = settings
        self.repository: RefreshTokenRepository = repository
        self.now: Callable[[], datetime] = now

    def create_access_token(self, user: UserResponse) -> str:
        """
        Sign a short-lived access token for a user.

        Args:
            user (UserResponse): The user the token is for.

        Returns:
            str: The encoded JWT.
        """
        issued_at: datetime = self.now()
        claims: dict[str, Any] = {
            "sub": user.id,
            "role": user.role.value,
            "type": ACCESS_TYPE,
            "jti": str(uuid4()),
            "iat": issued_at,
            "exp": issued_at + timedelta(minutes=self.settings.access_token_minutes),
        }

        return encode(claims, self.settings.secret_key, algorithm=ALGORITHM)

    def decode_access_token(self, token: str) -> str:
        """
        Check an access token's signature, expiration and type.

        Args:
            token (str): The encoded JWT.

        Returns:
            str: The user ID in the token's `sub` claim.

        Raises:
            InvalidTokenError: If the token is malformed, badly signed, expired or not an access
                token.
        """
        try:
            claims: dict[str, Any] = decode(
                token,
                self.settings.secret_key,
                algorithms=[ALGORITHM],
                options={
                    "require": ["sub", "type", "exp", "iat"],
                    "verify_exp": False,
                    "verify_iat": False,
                },
            )
        except JWTError as exception:
            raise InvalidTokenError(f"undecodable access token: {exception}") from exception

        # Expiration is checked against self.now, not the system clock, so tests control time.
        if claims["exp"] <= self.now().timestamp():
            raise InvalidTokenError("expired access token")

        if claims["type"] != ACCESS_TYPE:
            raise InvalidTokenError(f"token type '{claims['type']}' used as access token")

        return claims["sub"]

    def issue_pair(self, user: UserResponse) -> TokenResponse:
        """
        Issue an access token and a new refresh token for a user.

        Args:
            user (UserResponse): The user the tokens are for.

        Returns:
            TokenResponse: The access token, the refresh token and the access token lifetime.
        """
        refresh_token: str = token_urlsafe(48)
        expires_at: datetime = self.now() + timedelta(days=self.settings.refresh_token_days)

        self.repository.create(_hash(refresh_token), user.id, expires_at)

        return TokenResponse(
            access_token=self.create_access_token(user),
            refresh_token=refresh_token,
            expires_in=self.settings.access_token_minutes * 60,
        )

    def _reject_unusable(self, token_hash: str, now: datetime) -> NoReturn:
        """
        Explain why a token could not be consumed, revoking every token of its user on reuse.

        Any use of a known, unexpired token that was not the one that consumed it means the token
        was copied: every token of that user is revoked, so whoever holds the copies must log in
        again. The revoke-all waits for a rotation of the same user in progress, so the token that
        rotation stores is revoked too.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            now (datetime): The time of the attempt (UTC).

        Raises:
            InvalidTokenError: Always: the token is unknown, expired or reused.
        """
        stored: dict[str, Any] | None = self.repository.get(token_hash)

        if stored is None:
            raise InvalidTokenError("unknown refresh token")

        if stored["revoked_at"] is None and stored["expires_at"] <= now:
            raise InvalidTokenError("expired refresh token")

        self.repository.revoke_all_for_user(stored["user_id"], now)

        logger.warning(
            "Revoked refresh token reused; all tokens revoked — id='{}'.", stored["user_id"]
        )

        raise InvalidTokenError("reused refresh token")

    def consume_refresh_token(self, token: str) -> str:
        """
        Revoke a valid refresh token, so it can be used only once, and return its user.

        The revocation is the check: only the caller whose conditional revoke changed the row
        gets the user back, even when two requests send the same token at the same time. Any
        other use of a known, unexpired token is reuse (see _reject_unusable).

        Args:
            token (str): The refresh token.

        Returns:
            str: The UUID of the token's user.

        Raises:
            InvalidTokenError: If the token is unknown, revoked, reused or expired.
        """
        token_hash: str = _hash(token)
        now: datetime = self.now()
        user_id: str | None = self.repository.consume(token_hash, now)

        if user_id is None:
            self._reject_unusable(token_hash, now)

        return user_id

    def rotate_refresh_token(
        self, token: str, load_user: Callable[[str], UserResponse]
    ) -> TokenResponse:
        """
        Consume a refresh token and issue the next pair, in one transaction.

        Consuming locks the user's row until the new refresh token is stored, so a concurrent
        reuse of the old token, which revokes every token of the user, waits and then revokes
        the new one too: a copied token can never leave a live successor behind.

        load_user runs inside the transaction. When it refuses the user (blocked, inactive,
        gone), the consumed token stays revoked and no pair is issued.

        Args:
            token (str): The refresh token.
            load_user (Callable[[str], UserResponse]): Loads the token's user and checks they may
                still use the API.

        Returns:
            TokenResponse: The new access and refresh tokens.

        Raises:
            InvalidTokenError: If the token is unknown, revoked, reused or expired, or load_user
                says the user no longer exists.
            UserBlockedError: If load_user finds the user blocked.
            UserInactiveError: If load_user finds the user inactive.
        """
        token_hash: str = _hash(token)
        now: datetime = self.now()
        refused: InvalidTokenError | UserBlockedError | UserInactiveError | None = None
        pair: TokenResponse | None = None

        with self.repository.transaction():
            user_id: str | None = self.repository.consume(token_hash, now)

            if user_id is not None:
                try:
                    user: UserResponse = load_user(user_id)
                except (InvalidTokenError, UserBlockedError, UserInactiveError) as exception:
                    refused = exception  # raised after the commit, which keeps the revocation
                else:
                    pair = self.issue_pair(user)

        if refused is not None:
            raise refused

        if pair is None:
            self._reject_unusable(token_hash, now)

        logger.info("Tokens refreshed — id='{}'.", user_id)

        return pair

    def revoke_refresh_token(self, token: str) -> None:
        """
        Revoke one refresh token. Unknown or already revoked tokens are ignored.

        Args:
            token (str): The refresh token.
        """
        self.repository.revoke(_hash(token), self.now())

    def revoke_all(self, user_id: str) -> None:
        """
        Revoke every refresh token of a user.

        Args:
            user_id (str): The UUID of the user.
        """
        self.repository.revoke_all_for_user(user_id, self.now())
