"""
User Service

Business logic layer that orchestrates operations between routes and the repository.
"""

from __future__ import annotations

from collections.abc import Callable
from functools import cache
from secrets import token_urlsafe
from typing import Any
from uuid import UUID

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
    UserNotFoundError,
    load_max_login_attempts,
)
from dummy_user_manager.repositories import (
    InviteRepository,
    RefreshTokenRepository,
    UserRepository,
)
from dummy_user_manager.schemas import (
    MAX_PASSWORD_BYTES,
    PasswordChange,
    ProfileUpdate,
    Role,
    UserCreate,
    UserListResponse,
    UserResponse,
    UserUpdate,
    stored_email,
)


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
    long, and bcrypt 5 refuses it; it counts as a wrong password instead of raising. Its first bytes
    are checked all the same: without the time of a check, the write that counts a wrong password
    would tell which emails exist.

    Args:
        plain (str): The plain-text password.
        hashed (bytes): The bcrypt hash.

    Returns:
        bool: True when the password matches.
    """
    encoded: bytes = plain.encode()
    matches: bool = checkpw(encoded[:MAX_PASSWORD_BYTES], hashed)

    return matches and len(encoded) <= MAX_PASSWORD_BYTES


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
        is_pending=data["is_pending"],
        created_at=data["created_at"],
        updated_at=data["updated_at"],
    )


def ensure_can_log_in(data: dict[str, Any]) -> None:
    """
    Refuse a blocked or inactive user. Blocked is checked first, so a user that is both gets
    UserBlockedError.

    Args:
        data (dict[str, Any]): Raw user record dict as returned by the repository.

    Raises:
        UserBlockedError: If the user is blocked.
        UserInactiveError: If the user is inactive.
    """
    if data["is_blocked"]:
        raise UserBlockedError(data["id"])

    if not data["is_active"]:
        raise UserInactiveError(data["id"])


class UserService:
    """
    Business logic layer for user operations.
    """

    def __init__(
        self,
        repository: UserRepository,
        tokens: RefreshTokenRepository,
        invites: InviteRepository,
        pwned: PwnedPasswordsClient | None = None,
        breach_mode: BreachCheckMode = BreachCheckMode.OFF,
    ) -> None:
        """
        Initialize UserService with its repositories and the breached password check.

        Args:
            repository (UserRepository): The repository instance used for user data.
            tokens (RefreshTokenRepository): Storage of refresh tokens, revoked when a user loses
                access or changes password.
            invites (InviteRepository): Storage of invites, cancelled when a user gets a password
                or is inactivated. All three repositories share one Database.
            pwned (PwnedPasswordsClient | None): Gateway to the Pwned Passwords API; None turns
                the check off.
            breach_mode (BreachCheckMode): What to do with a breached password; OFF by default,
                so only callers wired to the BREACHED_PASSWORD_CHECK setting reach the network.
        """
        self.repository: UserRepository = repository
        self.tokens: RefreshTokenRepository = tokens
        self.invites: InviteRepository = invites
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

    def hash_new_password(self, password: str) -> str:
        """
        Check a new password against known data breaches and hash it. Slow, so never call it inside
        a transaction.

        Args:
            password (str): The new plain-text password; never logged.

        Returns:
            str: The bcrypt hash, for `store_password()`.

        Raises:
            BreachedPasswordError: If the password appears in a data breach (enforce mode).
        """
        self._ensure_not_breached(password)

        return _hash_password(password)

    def store_password(
        self, user_id: str, hashed: str, fields: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """
        Give a user a new password: they are no longer pending, their invite is cancelled and their
        refresh tokens are revoked.

        Call it inside `self.repository.run()`.

        Args:
            user_id (str): The UUID of the user.
            hashed (str): The bcrypt hash of the password.
            fields (dict[str, Any] | None): Other columns to update with it.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            EmailAlreadyExistsError: If `fields` has an email that is already in use.
        """
        data: dict[str, Any] = self.repository.update(
            user_id, {**(fields or {}), "password": hashed, "is_pending": False}
        )

        self.invites.delete(data["id"])
        self._revoke_tokens(data["id"])

        return data

    def _lock_user(self, user_id: str) -> tuple[dict[str, Any], bool]:
        """
        Lock every usable admin and then the user, and tell whether the user is the last usable
        admin. An admin is usable when active, not blocked and with a password set: one who can log
        in.

        Call it inside `self.repository.run()`, before the write it guards: the rows stay
        locked until that write commits. The user is read after the locks, so a role or state
        that changed while waiting for them counts.

        Args:
            user_id (str): The UUID of the user about to lose access or the admin role.

        Returns:
            tuple[dict[str, Any], bool]: The user as it is now, and whether no other admin could
                log in without them.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        usable_admins: set[str] = self.repository.lock_active_admins()
        data: dict[str, Any] = self.repository.lock(user_id)
        is_usable_admin: bool = (
            data["role"] == Role.ADMIN
            and data["is_active"]
            and not data["is_blocked"]
            and not data["is_pending"]
        )

        # The others, not a count: a user who became usable while this waited for their row is not
        # in the set, and the admins who are in it are still locked and usable.
        return data, is_usable_admin and not usable_admins - {data["id"]}

    def _ensure_not_last_admin(self, user_id: str) -> None:
        """
        Refuse an action that would leave the system without a usable admin (see _lock_user).

        Args:
            user_id (str): The UUID of the user about to be inactivated or deleted.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            LastAdminError: If the user is the last usable admin.
        """
        is_last_admin: bool
        _, is_last_admin = self._lock_user(user_id)

        if is_last_admin:
            raise LastAdminError(user_id)

    def _revoke_tokens(self, user_id: str) -> None:
        """
        Revoke every refresh token of a user, so their sessions cannot be refreshed. They are
        deleted, so that an old one cannot pass for a reuse and end the sessions that come later.

        Call it inside `self.repository.run()` (both repositories share the Database),
        together with the write that calls for it: both happen or neither does.

        Args:
            user_id (str): The UUID of the user.
        """
        self.tokens.delete_all_for_user(user_id)

    def _count_failed_login(self, data: dict[str, Any]) -> None:
        """
        Count a wrong password, at login or as the current one of a password change, and block the
        user once MAX_LOGIN_ATTEMPTS is reached, unless that would leave the system without a usable
        admin: then it only logs a warning.

        A user already blocked or inactive is left as they are, and so is a pending one: there is
        no password to guess, and whoever knows the email could otherwise block them before they
        accept the invite. A user deleted meanwhile has nothing to count.

        The count commits first, on its own: the admins must be locked before the user's row, and
        most failures never need them. So the state is read again under the locks, and a user who
        logged in or was unblocked in the meantime is not blocked.

        Args:
            data (dict[str, Any]): The user as read before the password was checked.
        """
        if not data["is_active"] or data["is_blocked"] or data["is_pending"]:
            return

        user_id: str = data["id"]
        max_attempts: int = load_max_login_attempts()

        def block_unless_last_admin() -> tuple[int, bool] | None:
            """
            Block the user, if the state read under the locks still calls for it.

            Returns:
                tuple[int, bool] | None: The failed attempts and whether the user is the last
                    usable admin, who is not blocked; None when there is nothing to do.
            """
            current: dict[str, Any]
            is_last_admin: bool
            current, is_last_admin = self._lock_user(user_id)
            attempts: int = current["failed_login_attempts"]

            if current["is_blocked"] or not current["is_active"] or attempts < max_attempts:
                return None

            if not is_last_admin:
                self.repository.block(user_id)

            return attempts, is_last_admin

        try:
            if self.repository.increment_failed_attempts(user_id) < max_attempts:
                return

            outcome: tuple[int, bool] | None = self.repository.run(block_unless_last_admin)
        except UserNotFoundError:
            return

        if outcome is None:
            return

        attempts, is_last_admin = outcome

        if is_last_admin:
            logger.warning(
                "Last usable admin not blocked after {} failed login attempts — id='{}'.",
                attempts,
                user_id,
            )
        else:
            logger.warning(
                "User blocked after {} failed login attempts — id='{}'.", attempts, user_id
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

        logger.debug("Fetched user id='{}'.", data["id"])

        return _to_response(data)

    def create_user(self, payload: UserCreate) -> UserResponse:
        """
        Create a new user, hashing the password before persisting. Without a password the user is
        pending: they cannot log in until they accept an invite (see InviteService) or an admin
        sets a password.

        Args:
            payload (UserCreate): Validated request data with name, email, role and maybe a
                password.

        Returns:
            UserResponse: The newly created user record.

        Raises:
            BreachedPasswordError: If the password appears in a data breach (enforce mode).
            EmailAlreadyExistsError: If the email is already registered.
        """
        is_pending: bool = payload.password is None
        # The secret of a pending user is thrown away, so every login is a wrong password.
        hashed: str = (
            _hash_password(token_urlsafe(32))
            if payload.password is None
            else self.hash_new_password(payload.password)
        )
        data: dict[str, Any] = self.repository.create(
            name=payload.name,
            email=payload.email,
            hashed_password=hashed,
            role=payload.role.value,
            is_pending=is_pending,
        )

        logger.info(
            "User created — id='{}', email='{}', role='{}', is_pending={}.",
            data["id"],
            data["email"],
            data["role"],
            data["is_pending"],
        )

        return _to_response(data)

    def has_admin(self) -> bool:
        """
        Tell whether any admin with a password exists, active or not.

        Returns:
            bool: True when at least one does.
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

        A new password revokes the user's refresh tokens, ends the pending state and cancels the
        invite. Demoting the last usable admin (see _lock_user) is refused.

        Args:
            user_id (str): The UUID of the user to update.
            payload (UserUpdate): Partial update data; only non-None fields are applied.

        Returns:
            UserResponse: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            BreachedPasswordError: If the new password appears in a data breach (enforce mode).
            EmailAlreadyExistsError: If the new email is already in use.
            LastAdminError: If the update would demote the last usable admin.
        """
        self.repository.get_by_id(user_id)  # an unknown user is a 404 before any slow work

        fields: dict[str, Any] = {}

        if payload.name is not None:
            fields["name"] = payload.name

        if payload.email is not None:
            fields["email"] = payload.email

        hashed: str | None = (
            None if payload.password is None else self.hash_new_password(payload.password)
        )

        def write() -> tuple[dict[str, Any], list[str]]:
            """
            Check the role against the last usable admin and write the fields.

            Returns:
                tuple[dict[str, Any], list[str]]: The updated user and the columns written.
            """
            changes: dict[str, Any] = dict(fields)

            if payload.role is not None:
                current: dict[str, Any]
                is_last_admin: bool
                current, is_last_admin = self._lock_user(user_id)

                if payload.role != current["role"]:
                    if is_last_admin:
                        raise LastAdminError(user_id)

                    changes["role"] = payload.role.value

            data: dict[str, Any] = (
                self.repository.update(user_id, changes)
                if hashed is None
                else self.store_password(user_id, hashed, changes)
            )

            return data, [*changes, *([] if hashed is None else ["password"])]

        updated: dict[str, Any]
        changed: list[str]
        updated, changed = self.repository.run(write)

        logger.info("User updated — id='{}', fields={}.", updated["id"], changed)

        return _to_response(updated)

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

        A wrong current password counts toward the lockout exactly as a wrong password at login
        does (see _count_failed_login), so a stolen access token cannot guess it with no limit; the
        attempt that blocks still gets IncorrectPasswordError. A change that succeeds resets the
        count, as a login does.

        The checks run without a connection, so the user may change meanwhile: before writing, the
        row is locked and compared with what was checked. A password changed in between makes the
        current one wrong.

        Args:
            user_id (str): The UUID of the user changing their password.
            payload (PasswordChange): The current and the new password.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            IncorrectPasswordError: If the current password does not match.
            BreachedPasswordError: If the new password appears in a data breach (enforce mode).
            UserBlockedError: If the user was blocked in the meantime.
            UserInactiveError: If the user was inactivated in the meantime.
        """
        data: dict[str, Any] = self.repository.get_by_id(user_id)

        if not _verify_password(payload.current_password, data["password"].encode()):
            self._count_failed_login(data)

            raise IncorrectPasswordError()

        hashed: str = self.hash_new_password(payload.new_password)

        def write() -> None:
            """
            Store the password, if the user is still as they were checked.
            """
            current: dict[str, Any] = self.repository.lock(user_id)

            if current["password"] != data["password"]:
                raise IncorrectPasswordError()

            ensure_can_log_in(current)

            # Read under the lock, so a wrong password counted meanwhile is cleared too.
            if current["failed_login_attempts"]:
                self.repository.reset_failed_attempts(user_id)

            self.store_password(user_id, hashed)

        self.repository.run(write)

        logger.info("Password changed — id='{}'.", user_id)

    def inactivate_user(self, user_id: str) -> UserResponse:
        """
        Set a user's is_active flag to False, revoke their refresh tokens and cancel their invite.

        Args:
            user_id (str): The UUID of the user to inactivate.

        Returns:
            UserResponse: The updated user record with is_active set to False.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            LastAdminError: If the user is the last usable admin.
        """

        def write() -> dict[str, Any]:
            """
            Inactivate the user and end their sessions.

            Returns:
                dict[str, Any]: The updated user.
            """
            self._ensure_not_last_admin(user_id)

            data: dict[str, Any] = self.repository.inactivate(user_id)

            self.invites.delete(data["id"])
            self._revoke_tokens(data["id"])

            return data

        updated: dict[str, Any] = self.repository.run(write)

        logger.info("User inactivated — id='{}'.", updated["id"])

        return _to_response(updated)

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

        logger.info("User reactivated — id='{}'.", data["id"])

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

        logger.info("User unblocked — id='{}'.", data["id"])

        return _to_response(data)

    def _find_by_email(self, email: str) -> dict[str, Any]:
        """
        Find the user an email typed at login belongs to: as it was typed, in lowercase, or else in
        the form a creation would have stored, so that a user can log in with the email they were
        registered with (`xn--` domains, an accent typed as two characters).

        As typed comes first because storing a stored email again can change it: a few Greek
        letters compose only once they are in lowercase.

        Args:
            email (str): The email, as typed.

        Returns:
            dict[str, Any]: The user record.

        Raises:
            UserEmailNotFoundError: If no user has it.
        """
        typed: str = email.strip().lower()

        try:
            return self.repository.get_by_email(typed)
        except UserEmailNotFoundError:
            stored: str | None = stored_email(email)

            if stored is None or stored == typed:
                raise

            return self.repository.get_by_email(stored)

    def login[Session](
        self, email: str, password: str, start_session: Callable[[UserResponse], Session]
    ) -> Session:
        """
        Authenticate a user by email and password, and start their session.

        The password is checked first, so every wrong password gets the same
        InvalidCredentialsError, whether the email is unknown or the user is blocked or inactive:
        only someone who knows the password learns the account's state. Every path runs one
        bcrypt check, so the time taken reveals nothing either.

        A wrong password increments failed_login_attempts and blocks the user once the count
        reaches MAX_LOGIN_ATTEMPTS. A user that is already blocked or inactive is left unchanged,
        and so is a pending one: there is no password to guess, and whoever knows the email could
        otherwise block them before they accept the invite.
        The last usable admin is never blocked (see _count_failed_login).

        The password is checked without a connection, so the user may change meanwhile. The row is
        then locked and compared with what was checked, and start_session runs under that lock, in
        the same transaction: a password change or an inactivation comes either before it, and the
        login is refused, or after it, and revokes the new session too. A successful login resets
        the counter.

        Args:
            email (str): The email address of the user attempting to log in.
            password (str): The plain-text password to verify.
            start_session (Callable[[UserResponse], Session]): Stores the user's new session and
                returns it. It must use the same Database, and do nothing slow nor anything outside
                it: a deadlock makes it run again.

        Returns:
            Session: What start_session returned.

        Raises:
            InvalidCredentialsError: If the email is not found or the password is wrong.
            UserBlockedError: If the password is right and the user is blocked.
            UserInactiveError: If the password is right and the user is inactive.
        """
        try:
            data: dict[str, Any] = self._find_by_email(email)
        except UserEmailNotFoundError:
            # Same bcrypt cost as a real user, so the time taken does not reveal the email.
            _verify_password(password, _dummy_hash())

            raise InvalidCredentialsError() from None

        try:
            if not _verify_password(password, data["password"].encode()):
                self._count_failed_login(data)

                raise InvalidCredentialsError()

            def open_session() -> Session:
                """
                Start the session, if the user is still as they were checked.

                Returns:
                    Session: What start_session returned.
                """
                current: dict[str, Any] = self.repository.lock(data["id"])

                if current["password"] != data["password"]:
                    raise InvalidCredentialsError()

                ensure_can_log_in(current)

                self.repository.reset_failed_attempts(current["id"])

                return start_session(_to_response(current))

            session: Session = self.repository.run(open_session)
        except UserNotFoundError:
            # Deleted since the first read: the same answer as an email that never existed.
            raise InvalidCredentialsError() from None

        logger.info("User logged in — id='{}'.", data["id"])

        return session

    def delete_user(self, user_id: str) -> None:
        """
        Permanently delete a user; the database deletes their tokens and invite with them.

        Args:
            user_id (str): The UUID of the user to delete.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            LastAdminError: If the user is the last usable admin.
        """

        def write() -> None:
            """
            Delete the user, unless nobody else could log in as an admin.
            """
            self._ensure_not_last_admin(user_id)
            self.repository.delete(user_id)

        self.repository.run(write)

        logger.info("User deleted — id='{}'.", UUID(user_id))
