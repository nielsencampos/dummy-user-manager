"""
User Service

Business logic layer that orchestrates operations between routes and the repository.
"""

from __future__ import annotations

from functools import cache
from secrets import token_urlsafe
from typing import Any

from bcrypt import checkpw, gensalt, hashpw
from loguru import logger

from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import (
    BreachCheckMode,
    BreachCheckUnavailableError,
    BreachedPasswordError,
    IncorrectPasswordError,
    InvalidCredentialsError,
    LastAdminError,
    UserBlockedError,
    UserEmailNotFoundError,
    UserInactiveError,
    load_max_login_attempts,
)
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import (
    MAX_PASSWORD_BYTES,
    PasswordChange,
    ProfileUpdate,
    Role,
    UserCreate,
    UserListResponse,
    UserResponse,
    UserUpdate,
)

from .token_service import utc_now


def _hash_password(plain: str) -> str:
    """
    Return the bcrypt hash of a plain-text password.

    Args:
        plain (str): The plain-text password to hash.

    Returns:
        str: The bcrypt-hashed password.
    """
    return hashpw(plain.encode(), gensalt()).decode()


@cache
def _dummy_hash() -> bytes:
    """
    Return a bcrypt hash of a random value, made once, to check passwords against when the email
    is unknown, so that login takes as long as for a real user.

    Returns:
        bytes: The bcrypt hash.
    """
    return hashpw(token_urlsafe(32).encode(), gensalt())


def _verify_password(plain: str, hashed: bytes) -> bool:
    """
    Check a plain-text password against a bcrypt hash.

    A password longer than MAX_PASSWORD_BYTES can never match, since no stored password is that
    long, and bcrypt 5 refuses it; it counts as a wrong password instead of raising.

    Args:
        plain (str): The plain-text password.
        hashed (bytes): The bcrypt hash.

    Returns:
        bool: True when the password matches.
    """
    encoded: bytes = plain.encode()

    if len(encoded) > MAX_PASSWORD_BYTES:
        return False

    return checkpw(encoded, hashed)


def _to_response(data: dict[str, Any]) -> UserResponse:
    """
    Convert a raw user dict from the repository into a UserResponse.

    Args:
        data (dict[str, Any]): Raw user record dict as returned by the repository.

    Returns:
        UserResponse: The serialized user response model.
    """
    return UserResponse(
        id=data["id"],
        name=data["name"],
        email=data["email"],
        role=Role(data["role"]),
        is_active=data["is_active"],
        is_blocked=data["is_blocked"],
        created_at=data["created_at"],
        updated_at=data["updated_at"],
    )


class UserService:
    """
    Business logic layer for user operations.
    """

    def __init__(
        self,
        repository: UserRepository,
        tokens: RefreshTokenRepository,
        pwned: PwnedPasswordsClient | None = None,
        breach_mode: BreachCheckMode = BreachCheckMode.OFF,
    ) -> None:
        """
        Initialize UserService with its repositories and the breached password check.

        Args:
            repository (UserRepository): The repository instance used for user data.
            tokens (RefreshTokenRepository): Storage of refresh tokens, revoked when a user loses
                access or changes password.
            pwned (PwnedPasswordsClient | None): Gateway to the Pwned Passwords API; None turns
                the check off.
            breach_mode (BreachCheckMode): What to do with a breached password; OFF by default,
                so only callers wired to the BREACHED_PASSWORD_CHECK setting reach the network.
        """
        self.repository: UserRepository = repository
        self.tokens: RefreshTokenRepository = tokens
        self.pwned: PwnedPasswordsClient | None = pwned
        self.breach_mode: BreachCheckMode = breach_mode

    def _ensure_not_breached(self, password: str) -> None:
        """
        Check a new password against known data breaches, as BREACHED_PASSWORD_CHECK says.

        When the check gets no answer, the password is let through (fail-open) with a warning,
        so an outage of the API does not stop admins from creating users.

        Args:
            password (str): The new plain-text password; never logged.

        Raises:
            BreachedPasswordError: If the password is breached and the mode is ENFORCE.
        """
        if self.pwned is None or self.breach_mode == BreachCheckMode.OFF:
            return

        try:
            breached: bool = self.pwned.is_breached(password)
        except BreachCheckUnavailableError as exception:
            logger.warning(
                "Breached password check skipped, password allowed — reason='{}'.",
                exception.reason,
            )

            return

        if not breached:
            return

        if self.breach_mode == BreachCheckMode.WARN:
            logger.warning("Breached password allowed (BREACHED_PASSWORD_CHECK=warn).")

            return

        raise BreachedPasswordError()

    def _ensure_not_last_admin(self, data: dict[str, Any]) -> None:
        """
        Refuse an action that would leave the system without an active admin.

        Call it inside `self.repository.transaction()`, together with the write it guards: the
        active admins stay locked until that write commits.

        Args:
            data (dict[str, Any]): The user about to be inactivated, deleted or demoted.

        Raises:
            LastAdminError: If the user is the only active admin.
        """
        if data["role"] != Role.ADMIN or not data["is_active"]:
            return

        if self.repository.lock_active_admins() <= 1:
            raise LastAdminError(data["id"])

    def _revoke_tokens(self, user_id: str) -> None:
        """
        Revoke every refresh token of a user, so their sessions cannot be refreshed.

        Call it inside `self.repository.transaction()` (both repositories share the connection),
        together with the write that calls for it: both happen or neither does.

        Args:
            user_id (str): The UUID of the user.
        """
        self.tokens.revoke_all_for_user(user_id, utc_now())

    def _count_failed_login(self, user_id: str) -> None:
        """
        Count a wrong password and block the user once MAX_LOGIN_ATTEMPTS is reached.

        Args:
            user_id (str): The UUID of the active, unblocked user.
        """
        new_count: int = self.repository.increment_failed_attempts(user_id)

        if new_count >= load_max_login_attempts():
            self.repository.block(user_id)

            logger.warning(
                "User blocked after {} failed login attempts — id='{}'.", new_count, user_id
            )

    def list_users(
        self,
        limit: int = 20,
        offset: int = 0,
        name: str | None = None,
        email: str | None = None,
        is_active: bool | None = None,
    ) -> UserListResponse:
        """
        Return a paginated and optionally filtered list of users.

        Args:
            limit (int): Maximum number of records to return.
            offset (int): Number of records to skip before returning results.
            name (str | None): Optional partial name filter.
            email (str | None): Optional partial email filter.
            is_active (bool | None): Optional filter by active status.

        Returns:
            UserListResponse: Total count and the matching user records.
        """
        users_data: list[dict[str, Any]]
        total: int

        users_data, total = self.repository.get_all(
            limit=limit,
            offset=offset,
            name=name,
            email=email,
            is_active=is_active,
        )

        logger.debug("Listed users — total={}, limit={}, offset={}.", total, limit, offset)

        return UserListResponse(
            total=total,
            limit=limit,
            offset=offset,
            users=[_to_response(u) for u in users_data],
        )

    def get_user(self, user_id: str) -> UserResponse:
        """
        Return a single user by ID.

        Args:
            user_id (str): The UUID of the user to retrieve.

        Returns:
            UserResponse: The matching user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        data: dict[str, Any] = self.repository.get_by_id(user_id)

        logger.debug("Fetched user id='{}'.", user_id)

        return _to_response(data)

    def create_user(self, payload: UserCreate) -> UserResponse:
        """
        Create a new user, hashing the password before persisting.

        Args:
            payload (UserCreate): Validated request data with name, email, password and role.

        Returns:
            UserResponse: The newly created user record.

        Raises:
            BreachedPasswordError: If the password appears in a data breach (enforce mode).
            EmailAlreadyExistsError: If the email is already registered.
        """
        self._ensure_not_breached(payload.password)

        hashed: str = _hash_password(payload.password)
        data: dict[str, Any] = self.repository.create(
            name=payload.name,
            email=payload.email,
            hashed_password=hashed,
            role=payload.role.value,
        )

        logger.info(
            "User created — id='{}', email='{}', role='{}'.",
            data["id"],
            data["email"],
            data["role"],
        )

        return _to_response(data)

    def has_admin(self) -> bool:
        """
        Tell whether any admin exists, active or not.

        Returns:
            bool: True when at least one admin exists.
        """
        return self.repository.count_admins() > 0

    def create_admin(self, payload: UserCreate) -> UserResponse:
        """
        Create a user with the admin role, whatever role the payload carries.

        Args:
            payload (UserCreate): Validated name, email and password of the admin.

        Returns:
            UserResponse: The newly created admin.

        Raises:
            BreachedPasswordError: If the password appears in a data breach (enforce mode).
            EmailAlreadyExistsError: If the email is already registered.
        """
        return self.create_user(payload.model_copy(update={"role": Role.ADMIN}))

    def update_user(self, user_id: str, payload: UserUpdate) -> UserResponse:
        """
        Apply partial updates to a user, hashing the password if provided.

        A new password revokes the user's refresh tokens. Demoting the last active admin is
        refused.

        Args:
            user_id (str): The UUID of the user to update.
            payload (UserUpdate): Partial update data; only non-None fields are applied.

        Returns:
            UserResponse: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            BreachedPasswordError: If the new password appears in a data breach (enforce mode).
            EmailAlreadyExistsError: If the new email is already in use.
            LastAdminError: If the update would demote the last active admin.
        """
        current: dict[str, Any] = self.repository.get_by_id(user_id)
        fields: dict[str, Any] = {}

        if payload.name is not None:
            fields["name"] = payload.name

        if payload.email is not None:
            fields["email"] = payload.email

        if payload.password is not None:
            self._ensure_not_breached(payload.password)

            fields["password"] = _hash_password(payload.password)

        demoted: bool = False

        if payload.role is not None and payload.role != current["role"]:
            demoted = payload.role == Role.USER
            fields["role"] = payload.role.value

        with self.repository.transaction():
            if demoted:
                self._ensure_not_last_admin(current)

            data: dict[str, Any] = self.repository.update(user_id, fields)

            if "password" in fields:
                self._revoke_tokens(user_id)

        logger.info("User updated — id='{}', fields={}.", user_id, list(fields.keys()))

        return _to_response(data)

    def update_profile(self, user_id: str, payload: ProfileUpdate) -> UserResponse:
        """
        Update a user's own name and email.

        Args:
            user_id (str): The UUID of the user updating their profile.
            payload (ProfileUpdate): Partial update data; only non-None fields are applied.

        Returns:
            UserResponse: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            EmailAlreadyExistsError: If the new email is already in use.
        """
        return self.update_user(user_id, UserUpdate(name=payload.name, email=payload.email))

    def change_password(self, user_id: str, payload: PasswordChange) -> None:
        """
        Change a user's own password after checking the current one, and revoke their refresh
        tokens.

        Args:
            user_id (str): The UUID of the user changing their password.
            payload (PasswordChange): The current and the new password.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            IncorrectPasswordError: If the current password does not match.
            BreachedPasswordError: If the new password appears in a data breach (enforce mode).
        """
        data: dict[str, Any] = self.repository.get_by_id(user_id)

        if not _verify_password(payload.current_password, data["password"].encode()):
            raise IncorrectPasswordError()

        self._ensure_not_breached(payload.new_password)

        hashed: str = _hash_password(payload.new_password)

        with self.repository.transaction():
            self.repository.update(user_id, {"password": hashed})
            self._revoke_tokens(user_id)

        logger.info("Password changed — id='{}'.", user_id)

    def inactivate_user(self, user_id: str) -> UserResponse:
        """
        Set a user's is_active flag to False and revoke their refresh tokens.

        Args:
            user_id (str): The UUID of the user to inactivate.

        Returns:
            UserResponse: The updated user record with is_active set to False.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            LastAdminError: If the user is the last active admin.
        """
        with self.repository.transaction():
            self._ensure_not_last_admin(self.repository.get_by_id(user_id))

            data: dict[str, Any] = self.repository.inactivate(user_id)

            self._revoke_tokens(user_id)

        logger.info("User inactivated — id='{}'.", user_id)

        return _to_response(data)

    def reactivate_user(self, user_id: str) -> UserResponse:
        """
        Set a user's is_active to True, is_blocked to False, and reset failed_login_attempts.

        Args:
            user_id (str): The UUID of the user to reactivate.

        Returns:
            UserResponse: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        data: dict[str, Any] = self.repository.reactivate(user_id)

        logger.info("User reactivated — id='{}'.", user_id)

        return _to_response(data)

    def unblock_user(self, user_id: str) -> UserResponse:
        """
        Unblock a user: set is_active to True, is_blocked to False, and reset failed_login_attempts.

        Args:
            user_id (str): The UUID of the user to unblock.

        Returns:
            UserResponse: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        data: dict[str, Any] = self.repository.unblock(user_id)

        logger.info("User unblocked — id='{}'.", user_id)

        return _to_response(data)

    def login(self, email: str, password: str) -> UserResponse:
        """
        Authenticate a user by email and password.

        The password is checked first, so every wrong password gets the same
        InvalidCredentialsError, whether the email is unknown or the user is blocked or inactive:
        only someone who knows the password learns the account's state. Every path runs one
        bcrypt check, so the time taken reveals nothing either.

        A wrong password increments failed_login_attempts and blocks the user once the count
        reaches MAX_LOGIN_ATTEMPTS. A user that is already blocked or inactive is left unchanged.
        A successful login resets the counter.

        Args:
            email (str): The email address of the user attempting to log in.
            password (str): The plain-text password to verify.

        Returns:
            UserResponse: The authenticated user record.

        Raises:
            InvalidCredentialsError: If the email is not found or the password is wrong.
            UserBlockedError: If the password is right and the user is blocked.
            UserInactiveError: If the password is right and the user is inactive.
        """
        try:
            data: dict[str, Any] = self.repository.get_by_email(email.strip().lower())
        except UserEmailNotFoundError:
            # Same bcrypt cost as a real user, so the time taken does not reveal the email.
            _verify_password(password, _dummy_hash())

            raise InvalidCredentialsError() from None

        if not _verify_password(password, data["password"].encode()):
            if not data["is_blocked"] and data["is_active"]:
                self._count_failed_login(data["id"])

            raise InvalidCredentialsError()

        if data["is_blocked"]:
            raise UserBlockedError(data["id"])

        if not data["is_active"]:
            raise UserInactiveError(data["id"])

        self.repository.reset_failed_attempts(data["id"])
        logger.info("User logged in — id='{}'.", data["id"])

        return _to_response(data)

    def delete_user(self, user_id: str) -> None:
        """
        Permanently delete a user; the database deletes their refresh tokens with them.

        Args:
            user_id (str): The UUID of the user to delete.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            LastAdminError: If the user is the last active admin.
        """
        with self.repository.transaction():
            self._ensure_not_last_admin(self.repository.get_by_id(user_id))
            self.repository.delete(user_id)

        logger.info("User deleted — id='{}'.", user_id)
