"""
Invite Service

Creates and accepts invites: single-use random strings, stored as SHA-256 hashes, with which a user
created without a password sets one.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from secrets import token_urlsafe
from typing import Any, Final
from uuid import UUID

from loguru import logger

from dummy_user_manager.core import (
    InvalidInviteError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
    UserNotPendingError,
)
from dummy_user_manager.repositories import InviteRepository
from dummy_user_manager.schemas import INVITE_PREFIX, InviteAccept, InviteResponse

from .token_service import hash_token, utc_now
from .user_service import UserService, ensure_can_log_in

INVITE_LIFETIME: Final[timedelta] = timedelta(hours=24)


class InviteService:
    """
    Business rules of invites.
    """

    def __init__(
        self,
        users: UserService,
        repository: InviteRepository,
        now: Callable[[], datetime] = utc_now,
    ) -> None:
        """
        Initialize InviteService.

        Args:
            users (UserService): Checks, hashes and stores the new password.
            repository (InviteRepository): Storage for the invite hashes. On the same Database as
                the repositories of `users`.
            now (Callable[[], datetime]): Clock returning aware UTC time; tests replace it.
        """
        self.users: UserService = users
        self.repository: InviteRepository = repository
        self.now: Callable[[], datetime] = now

    def create(self, user_id: str) -> InviteResponse:
        """
        Create an invite for a user who has not set a password yet. The one they had stops working.

        Args:
            user_id (str): The UUID of the user.

        Returns:
            InviteResponse: The invite, shown this one time.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            UserNotPendingError: If the user already has a password.
            UserBlockedError: If the user is blocked, so could not accept it.
            UserInactiveError: If the user is inactive, so could not accept it.
        """
        invite: str = INVITE_PREFIX + token_urlsafe(32)

        def store() -> datetime:
            """
            Store the invite, if the user may get one.

            Returns:
                datetime: When it expires.
            """
            data: dict[str, Any] = self.users.repository.lock(user_id)

            if not data["is_pending"]:
                raise UserNotPendingError(user_id)

            ensure_can_log_in(data)

            expiration: datetime = self.now() + INVITE_LIFETIME

            self.repository.replace(data["id"], hash_token(invite), expiration)

            return expiration

        expires_at: datetime = self.users.repository.run(store)

        logger.info("Invite created — id='{}'.", UUID(user_id))

        return InviteResponse(invite=invite, expires_at=expires_at)

    def accept(self, payload: InviteAccept) -> None:
        """
        Set the password of an invite's user and spend the invite.

        The invite is looked up first, so an unknown one costs neither a hash nor a call to Pwned
        Passwords. Those run without a connection, so the invite and the user may change meanwhile:
        the user's row is then locked and both are checked again. A password that is refused, or a
        user who may not log in, leaves the invite as it was.

        Args:
            payload (InviteAccept): The invite and the new password.

        Raises:
            InvalidInviteError: If the invite is unknown, expired, used, replaced or cancelled, or
                its user is blocked or inactive.
            BreachedPasswordError: If the password appears in a data breach (enforce mode).
        """
        invite_hash: str = hash_token(payload.invite)
        stored: dict[str, Any] | None = self.repository.get(invite_hash)

        if stored is None:
            raise InvalidInviteError("unknown invite")

        if stored["expires_at"] <= self.now():
            raise InvalidInviteError("expired invite")

        user_id: str = stored["user_id"]
        hashed: str = self.users.hash_new_password(payload.password)

        def spend() -> None:
            """
            Spend the invite and store the password, if both are still as they were checked.
            """
            ensure_can_log_in(self.users.repository.lock(user_id))

            if not self.repository.consume(invite_hash, self.now()):
                raise InvalidInviteError("invite spent during the request")

            self.users.store_password(user_id, hashed)

        try:
            self.users.repository.run(spend)
        except (UserNotFoundError, UserBlockedError, UserInactiveError) as exception:
            raise InvalidInviteError(type(exception).__name__) from exception

        logger.info("Password set with an invite — id='{}'.", user_id)
