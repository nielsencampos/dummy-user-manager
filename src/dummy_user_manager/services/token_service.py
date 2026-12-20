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
REUSE_WARNING: Final[str] = "Revoked refresh token reused; all tokens revoked — id='{}'."


def utc_now() -> datetime:
    """
    Return the current time, aware, in UTC (the TIMESTAMPTZ columns come back the same way).

    Returns:
        datetime: The current UTC time.
    """
    return datetime.now(UTC)


def hash_token(token: str) -> str:
    """
    Return the SHA-256 hex digest of a refresh or personal token, the only form that is
    stored.

    Args:
        token (str): The token.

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
            # The class only: the message may quote the header, which anybody can write, and the
            # reason goes to the log.
            raise InvalidTokenError(
                f"undecodable access token ({type(exception).__name__})"
            ) from exception

        # Expiration is checked against self.now, not the system clock, so tests control time.
        if claims["exp"] <= self.now().timestamp():
            raise InvalidTokenError("expired access token")

        if claims["type"] != ACCESS_TYPE:
            raise InvalidTokenError("another type of token used as access token")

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

        self.repository.create(hash_token(refresh_token), user.id, expires_at)

        return TokenResponse(
            access_token=self.create_access_token(user),
            refresh_token=refresh_token,
            expires_in=self.settings.access_token_minutes * 60,
        )

    def start_session(self, user: UserResponse) -> TokenResponse:
        """
        Issue the first pair of a login, and delete the user's expired refresh tokens, so the
        table does not grow forever.

        Args:
            user (UserResponse): The user who logged in.

        Returns:
            TokenResponse: The access token, the refresh token and the access token lifetime.
        """
        self.repository.delete_expired(user.id, self.now())

        return self.issue_pair(user)

    def _reject_unusable(self, token_hash: str, now: datetime) -> NoReturn:
        """
        Explain why a token could not be consumed, ending every session of its user on reuse.

        Only a refresh leaves a revoked token behind, so any use of one (here or at a logout) means
        the token was copied: every token of that user is deleted, so whoever holds the copies must
        log in again. Deleted and not revoked, or the same copy would also end the sessions that
        come after that login.

        The token is read again under the lock on the user's row, in the transaction that deletes.
        So a rotation in progress ends first, and the token it stores is deleted too; and a new
        password that came first took this token with it, so the sessions after it are left alone.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            now (datetime): The time of the attempt (UTC).

        Raises:
            InvalidTokenError: Always: the token is unknown, expired or reused.
        """

        def end_sessions_on_reuse() -> tuple[str, str | None]:
            """
            Decide what is wrong with the token, and delete every token of the user on a reuse.

            Returns:
                tuple[str, str | None]: The reason, and the user's UUID when it was a reuse.
            """
            stored: dict[str, Any] | None = self.repository.get_locked(token_hash)

            if stored is None:
                return "unknown refresh token", None

            if stored["revoked_at"] is None and stored["expires_at"] <= now:
                return "expired refresh token", None

            self.repository.delete_all_for_user(stored["user_id"])

            return "reused refresh token", stored["user_id"]

        reason, reused_from = self.repository.run(end_sessions_on_reuse)

        if reused_from is not None:
            logger.warning(REUSE_WARNING, reused_from)

        raise InvalidTokenError(reason)

    def rotate_refresh_token(
        self, token: str, load_user: Callable[[str], UserResponse]
    ) -> TokenResponse:
        """
        Consume a refresh token and issue the next pair, in one transaction.

        Consuming locks the user's row until the new refresh token is stored, so a concurrent
        reuse of the old token, which ends every session of the user, waits and then ends
        the new one too: a copied token can never leave a live successor behind.

        load_user runs inside the transaction. When it refuses the user (blocked, inactive,
        gone), no pair is issued and the token is deleted: it was exchanged for nothing, so using it
        again is no reuse, and must not end the sessions from after an unblock.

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
        token_hash: str = hash_token(token)
        now: datetime = self.now()

        def rotate() -> tuple[str, TokenResponse | Exception] | None:
            """
            Revoke the token and store the next one, or delete it when its user is refused.

            Returns:
                tuple[str, TokenResponse | Exception] | None: The user's UUID, with the new pair or
                    why the user was refused; None when the token was not usable.
            """
            user_id: str | None = self.repository.consume(token_hash, now)

            if user_id is None:
                return None

            try:
                user: UserResponse = load_user(user_id)
            except (InvalidTokenError, UserBlockedError, UserInactiveError) as exception:
                self.repository.delete(token_hash)

                return user_id, exception  # raised after the commit, which keeps the deletion

            return user_id, self.issue_pair(user)

        rotated: tuple[str, TokenResponse | Exception] | None = self.repository.run(rotate)

        if rotated is None:
            self._reject_unusable(token_hash, now)

        owner, outcome = rotated

        if isinstance(outcome, Exception):
            raise outcome

        logger.info("Tokens refreshed — id='{}'.", owner)

        return outcome

    def revoke_refresh_token(self, token: str) -> None:
        """
        End one refresh token, for a logout. One that is unknown is left alone. One that a refresh
        already exchanged is a reuse, as at a refresh: the device that logs out had a copy that
        somebody else exchanged, so every token of the user is deleted.

        The token is read under the lock on the user's row, in the transaction that deletes, so a
        rotation of the same token in progress ends first: then the token is an exchanged one, and
        the one that the rotation stored is deleted too.

        Args:
            token (str): The refresh token.
        """
        token_hash: str = hash_token(token)

        def end() -> str | None:
            """
            Delete the token, or every token of the user when it was already exchanged.

            Returns:
                str | None: The user's UUID when it was a reuse.
            """
            stored: dict[str, Any] | None = self.repository.get_locked(token_hash)

            if stored is None:
                return None

            if stored["revoked_at"] is None:
                self.repository.delete(token_hash)

                return None

            self.repository.delete_all_for_user(stored["user_id"])

            return stored["user_id"]

        reused_from: str | None = self.repository.run(end)

        if reused_from is not None:
            logger.warning(REUSE_WARNING, reused_from)
