"""
User Service

Business logic layer that orchestrates operations between routes and the repository.
"""

from __future__ import annotations

from os import getenv
from typing import Any, Final

from bcrypt import checkpw, gensalt, hashpw
from loguru import logger
from pydantic import BaseModel, Field, validator

from dummy_user_manager.core import (
    InvalidCredentialsError,
    UserBlockedError,
    UserEmailNotFoundError,
    UserInactiveError,
)
from dummy_user_manager.repositories import UserRepository
from dummy_user_manager.schemas import (
    UserCreate,
    UserListResponse,
    UserResponse,
    UserUpdate,
)


MAX_LOGIN_ATTEMPTS: Final[int] = int(getenv("MAX_LOGIN_ATTEMPTS", "5"))


def _hash_password(plain: str) -> str:
    """
    Return the bcrypt hash of a plain-text password.

    Args:
        plain (str): The plain-text password to hash.

    Returns:
        str: The bcrypt-hashed password.
    """
    return hashpw(plain.encode(), gensalt()).decode()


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
        is_active=data["is_active"],
        is_blocked=data["is_blocked"],
        created_at=data["created_at"],
        updated_at=data["updated_at"],
    )


class UserService:
    """
    Business logic layer for user operations.
    """

    def __init__(self, repository: UserRepository) -> None:
        """
        Initialize UserService with a UserRepository instance.

        Args:
            repository (UserRepository): The repository instance used for data access.
        """
        self.repository: UserRepository = repository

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
            payload (UserCreate): Validated request data with name, email, and password.

        Returns:
            UserResponse: The newly created user record.

        Raises:
            EmailAlreadyExistsError: If the email is already registered.
        """
        hashed: str = _hash_password(payload.password)
        data: dict[str, Any] = self.repository.create(
            name=payload.name,
            email=payload.email,
            hashed_password=hashed,
        )

        logger.info("User created — id='{}', email='{}'.", data["id"], data["email"])

        return _to_response(data)

    def update_user(self, user_id: str, payload: UserUpdate) -> UserResponse:
        """
        Apply partial updates to a user, hashing the password if provided.

        Args:
            user_id (str): The UUID of the user to update.
            payload (UserUpdate): Partial update data; only non-None fields are applied.

        Returns:
            UserResponse: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            EmailAlreadyExistsError: If the new email is already in use.
        """
        fields: dict[str, Any] = {}

        if payload.name is not None:
            fields["name"] = payload.name

        if payload.email is not None:
            fields["email"] = payload.email

        if payload.password is not None:
            fields["password"] = _hash_password(payload.password)

        data: dict[str, Any] = self.repository.update(user_id, fields)

        logger.info("User updated — id='{}', fields={}.", user_id, list(fields.keys()))

        return _to_response(data)

    def inactivate_user(self, user_id: str) -> UserResponse:
        """
        Set a user's is_active flag to False.

        Args:
            user_id (str): The UUID of the user to inactivate.

        Returns:
            UserResponse: The updated user record with is_active set to False.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        data: dict[str, Any] = self.repository.inactivate(user_id)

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

        Increments failed_login_attempts on each wrong password. Blocks the user
        once the count reaches MAX_LOGIN_ATTEMPTS. Resets the counter on success.

        Args:
            email (str): The email address of the user attempting to log in.
            password (str): The plain-text password to verify.

        Returns:
            UserResponse: The authenticated user record.

        Raises:
            InvalidCredentialsError: If the email is not found or the password is wrong.
            UserBlockedError: If the user is blocked (before or after this attempt).
            UserInactiveError: If the user account is inactive.
        """
        try:
            data: dict[str, Any] = self.repository.get_by_email(email)
        except UserEmailNotFoundError:
            raise InvalidCredentialsError() from None

        if data["is_blocked"]:
            raise UserBlockedError(data["id"])

        if not data["is_active"]:
            raise UserInactiveError(data["id"])

        if not checkpw(password.encode(), data["password"].encode()):
            new_count: int = self.repository.increment_failed_attempts(data["id"])

            if new_count >= MAX_LOGIN_ATTEMPTS:
                self.repository.block(data["id"])

                logger.warning(
                    "User blocked after {} failed login attempts — id='{}'.",
                    new_count,
                    data["id"],
                )

                raise UserBlockedError(data["id"])

            raise InvalidCredentialsError() from None

        self.repository.reset_failed_attempts(data["id"])
        logger.info("User logged in — id='{}'.", data["id"])

        return _to_response(data)

    def delete_user(self, user_id: str) -> None:
        """
        Permanently delete a user from the database.

        Args:
            user_id (str): The UUID of the user to delete.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.repository.delete(user_id)

        logger.info("User deleted — id='{}'.", user_id)
