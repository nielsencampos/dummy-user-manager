"""
User Service

Business logic layer that orchestrates operations between routes and the repository.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from bcrypt import gensalt, hashpw
from loguru import logger

from dummy_user_manager.repositories.user_repository import UserRepository
from dummy_user_manager.schemas.user import (
    UserCreate,
    UserListResponse,
    UserResponse,
    UserUpdate,
)


def _hash_password(plain: str) -> str:
    """
    Return the bcrypt hash of a plain-text password.

    Args:
        plain: The plain-text password to hash.

    Returns:
        str: The bcrypt-hashed password.
    """
    return hashpw(plain.encode(), gensalt()).decode()


def _to_response(data: dict[str, Any]) -> UserResponse:
    """
    Convert a raw user dict from the repository into a UserResponse.

    Args:
        data: Raw user record dict as returned by the repository.

    Returns:
        UserResponse: The serialized user response model.
    """
    return UserResponse(
        id=data["id"],
        name=data["name"],
        email=data["email"],
        is_active=data["is_active"],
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
            repository: The repository instance used for data access.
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
            limit: Maximum number of records to return.
            offset: Number of records to skip before returning results.
            name: Optional partial name filter.
            email: Optional partial email filter.
            is_active: Optional filter by active status.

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
            user_id: The UUID of the user to retrieve.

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
            payload: Validated request data with name, email, and password.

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
            user_id: The UUID of the user to update.
            payload: Partial update data; only non-None fields are applied.

        Returns:
            UserResponse: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            EmailAlreadyExistsError: If the new email is already in use.
        """
        fields: dict[str, Any] = {}
        now: datetime = datetime.now(UTC)

        if payload.name is not None:
            fields["name"] = payload.name
        if payload.email is not None:
            fields["email"] = payload.email
        if payload.password is not None:
            fields["password"] = _hash_password(payload.password)

        if fields:
            fields["updated_at"] = now

        data: dict[str, Any] = self.repository.update(user_id, fields)
        logger.info("User updated — id='{}', fields={}.", user_id, list(fields.keys()))

        return _to_response(data)

    def inactivate_user(self, user_id: str) -> UserResponse:
        """
        Set a user's is_active flag to False.

        Args:
            user_id: The UUID of the user to inactivate.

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
        Set a user's is_active flag to True.

        Args:
            user_id: The UUID of the user to reactivate.

        Returns:
            UserResponse: The updated user record with is_active set to True.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        data: dict[str, Any] = self.repository.reactivate(user_id)
        logger.info("User reactivated — id='{}'.", user_id)

        return _to_response(data)

    def delete_user(self, user_id: str) -> None:
        """
        Permanently delete a user from the database.

        Args:
            user_id: The UUID of the user to delete.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.repository.delete(user_id)
        logger.info("User deleted — id='{}'.", user_id)
