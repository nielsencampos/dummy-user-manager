"""
Personal Token Service

Creates, lists, revokes and checks personal access tokens: random strings with a fixed prefix,
stored as SHA-256 hashes, that a user makes for a program such as the MCP server.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from secrets import token_urlsafe
from typing import Any, Final
from uuid import UUID

from loguru import logger

from dummy_user_manager.core import (
    InvalidTokenError,
    PersonalTokenLimitError,
    PersonalTokenNotFoundError,
)
from dummy_user_manager.repositories import PersonalTokenRepository, UserRepository
from dummy_user_manager.schemas import (
    PERSONAL_TOKEN_PREFIX,
    PersonalTokenCreate,
    PersonalTokenCreated,
    PersonalTokenListResponse,
    PersonalTokenResponse,
)

from .token_service import hash_token, utc_now

MAX_PERSONAL_TOKENS: Final[int] = 20
# The last use is written at most this often, so a busy token does not cost a write per request.
LAST_USE_INTERVAL: Final[timedelta] = timedelta(minutes=5)


class PersonalTokenService:
    """
    Business rules of personal access tokens.
    """

    def __init__(
        self,
        repository: PersonalTokenRepository,
        users: UserRepository,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        """
        Initialize PersonalTokenService.

        Args:
            repository (PersonalTokenRepository): Storage for the token hashes.
            users (UserRepository): Locks the owner while a token is created. On the same Database
                as `repository`.
            now (Callable[[], datetime]): Clock returning aware UTC time; tests replace it.
        """
        self.repository: PersonalTokenRepository = repository
        self.users: UserRepository = users
        self.now: Callable[[], datetime] = now

    def create(self, user_id: str, payload: PersonalTokenCreate) -> PersonalTokenCreated:
        """
        Create a token, and delete the user's expired and revoked ones, so the table does not grow
        forever. The owner's row is locked meanwhile, so requests at once cannot pass the limit.

        Args:
            user_id (str): The UUID of the owner.
            payload (PersonalTokenCreate): The name, the scope and the lifetime.

        Returns:
            PersonalTokenCreated: The token, shown this one time.

        Raises:
            UserNotFoundError: If the owner no longer exists.
            PersonalTokenLimitError: If the owner has too many usable tokens.
        """
        token: str = PERSONAL_TOKEN_PREFIX + token_urlsafe(32)

        def store() -> dict[str, Any]:
            """
            Store the token, if the owner is under the limit.

            Returns:
                dict[str, Any]: The stored token.
            """
            self.users.lock(user_id)

            now: datetime = self.now()

            self.repository.delete_unusable(user_id, now)

            if self.repository.count(user_id) >= MAX_PERSONAL_TOKENS:
                raise PersonalTokenLimitError(MAX_PERSONAL_TOKENS)

            return self.repository.create(
                user_id,
                payload.name,
                hash_token(token),
                payload.scope.value,
                now + timedelta(days=payload.expires_in_days),
            )

        row: dict[str, Any] = self.users.run(store)

        logger.info(
            "Personal token created — id='{}', token_id='{}', scope='{}'.",
            user_id,
            row["id"],
            row["scope"],
        )

        return PersonalTokenCreated(**row, token=token)

    def list_tokens(self, user_id: str) -> PersonalTokenListResponse:
        """
        Return a user's tokens that were not revoked. Expired ones stay until the next creation, so
        the owner can see why a program stopped working.

        Args:
            user_id (str): The UUID of the owner.

        Returns:
            PersonalTokenListResponse: The tokens, without the tokens themselves.
        """
        return PersonalTokenListResponse(
            tokens=[PersonalTokenResponse(**row) for row in self.repository.get_all(user_id)]
        )

    def revoke(self, user_id: str, token_id: str) -> None:
        """
        Revoke one of a user's tokens.

        Args:
            user_id (str): The UUID of the owner.
            token_id (str): The UUID of the token.

        Raises:
            PersonalTokenNotFoundError: If the user has no such token, or it was already revoked.
        """
        if not self.repository.revoke(user_id, token_id, self.now()):
            raise PersonalTokenNotFoundError(token_id)

        logger.info("Personal token revoked — id='{}', token_id='{}'.", user_id, UUID(token_id))

    def check(self, token: str) -> dict[str, Any]:
        """
        Find a token by its hash and check that it is usable.

        Args:
            token (str): The personal token.

        Returns:
            dict[str, Any]: The stored token, with its `user_id` and `scope`, for `record_use()`.

        Raises:
            InvalidTokenError: If the token is unknown, revoked or expired.
        """
        stored: dict[str, Any] | None = self.repository.get_by_hash(hash_token(token))

        if stored is None:
            raise InvalidTokenError("unknown personal token")

        if stored["revoked_at"] is not None:
            raise InvalidTokenError("revoked personal token")

        if stored["expires_at"] <= self.now():
            raise InvalidTokenError("expired personal token")

        return stored

    def record_use(self, stored: dict[str, Any]) -> None:
        """
        Record that a token was just used, at most once per LAST_USE_INTERVAL.

        Args:
            stored (dict[str, Any]): The token, as `check()` returned it.
        """
        now: datetime = self.now()
        stale: datetime = now - LAST_USE_INTERVAL
        last_used_at: datetime | None = stored["last_used_at"]

        if last_used_at is None or last_used_at <= stale:
            self.repository.record_use(stored["id"], now, stale)
