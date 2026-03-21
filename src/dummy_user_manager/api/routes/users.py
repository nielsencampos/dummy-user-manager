"""
User Routes

HTTP route handlers for the /users endpoints. Delegates business logic to UserService.
"""

from __future__ import annotations

from typing import Annotated

from duckdb import DuckDBPyConnection
from fastapi import APIRouter, Depends, HTTPException, Query, status
from loguru import logger

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    UserNotFoundError,
)
from dummy_user_manager.db import get_connection
from dummy_user_manager.repositories import UserRepository
from dummy_user_manager.schemas import (
    UserCreate,
    UserListResponse,
    UserResponse,
    UserUpdate,
)
from dummy_user_manager.services import UserService

USERS_ROUTER: APIRouter = APIRouter(prefix="/users", tags=["Users"])


def get_service() -> UserService:
    """
    Dependency that wires together the DB connection, repository, and service.

    Returns:
        UserService: A fully wired service instance ready to handle requests.
    """
    connection: DuckDBPyConnection = get_connection()
    repository: UserRepository = UserRepository(connection)

    return UserService(repository)


ServiceDep = Annotated[UserService, Depends(get_service)]


@USERS_ROUTER.get("", response_model=UserListResponse, summary="List users")
def list_users(
    service: ServiceDep,
    limit: int = Query(default=20, ge=1, le=100, description="Number of records to return"),
    offset: int = Query(default=0, ge=0, description="Number of records to skip"),
    name: str | None = Query(default=None, description="Filter by name (partial match)"),
    email: str | None = Query(default=None, description="Filter by email (partial match)"),
    is_active: bool | None = Query(default=None, description="Filter by active status"),
) -> UserListResponse:
    """
    Return a paginated list of users with optional filters.

    Args:
        service (ServiceDep): Injected UserService instance.
        limit (int): Maximum number of records to return (1-100).
        offset (int): Number of records to skip before returning results.
        name (str | None): Optional partial name filter.
        email (str | None): Optional partial email filter.
        is_active (bool | None): Optional filter by active status.

    Returns:
        UserListResponse: Total count and the matching user records.
    """
    return service.list_users(
        limit=limit, offset=offset, name=name, email=email, is_active=is_active
    )


@USERS_ROUTER.get("/{user_id}", response_model=UserResponse, summary="Get user by ID")
def get_user(user_id: str, service: ServiceDep) -> UserResponse:
    """
    Return a single user by their UUID.

    Args:
        user_id (str): The UUID of the user to retrieve.
        service (ServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The matching user record.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        return service.get_user(user_id)
    except UserNotFoundError as exception:
        logger.warning("User not found — id='{}'.", user_id)

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception


@USERS_ROUTER.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create user",
)
def create_user(payload: UserCreate, service: ServiceDep) -> UserResponse:
    """
    Create a new user. Returns 409 if the email is already in use.

    Args:
        payload (UserCreate): Validated request body with name, email, and password.
        service (ServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The newly created user record.

    Raises:
        HTTPException: 409 if the email is already registered.
    """
    try:
        return service.create_user(payload)
    except EmailAlreadyExistsError as exception:
        logger.warning("Duplicate email on create — email='{}'.", payload.email)

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exception)
        ) from exception


@USERS_ROUTER.put("/{user_id}", response_model=UserResponse, summary="Update user")
def update_user(user_id: str, payload: UserUpdate, service: ServiceDep) -> UserResponse:
    """
    Update one or more fields of an existing user.

    Args:
        user_id (str): The UUID of the user to update.
        payload (UserUpdate): Partial update body; only provided fields are applied.
        service (ServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record.

    Raises:
        HTTPException: 404 if the user does not exist.
        HTTPException: 409 if the new email is already in use.
    """
    try:
        return service.update_user(user_id, payload)
    except UserNotFoundError as exception:
        logger.warning("User not found on update — id='{}'.", user_id)

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception
    except EmailAlreadyExistsError as exception:
        logger.warning(
            "Duplicate email on update — id='{}', email='{}'.", user_id, payload.email
        )

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exception)
        ) from exception


@USERS_ROUTER.patch("/{user_id}/inactivate", response_model=UserResponse, summary="Inactivate user")
def inactivate_user(user_id: str, service: ServiceDep) -> UserResponse:
    """
    Set a user's is_active flag to False without deleting the record.

    Args:
        user_id (str): The UUID of the user to inactivate.
        service (ServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record with is_active set to False.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        return service.inactivate_user(user_id)
    except UserNotFoundError as exception:
        logger.warning("User not found on inactivate — id='{}'.", user_id)

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception


@USERS_ROUTER.patch("/{user_id}/reactivate", response_model=UserResponse, summary="Reactivate user")
def reactivate_user(user_id: str, service: ServiceDep) -> UserResponse:
    """
    Set a user's is_active flag to True without modifying any other fields.

    Args:
        user_id (str): The UUID of the user to reactivate.
        service (ServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record with is_active set to True.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        return service.reactivate_user(user_id)
    except UserNotFoundError as exception:
        logger.warning("User not found on reactivate — id='{}'.", user_id)

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception


@USERS_ROUTER.patch("/{user_id}/unblock", response_model=UserResponse, summary="Unblock user")
def unblock_user(user_id: str, service: ServiceDep) -> UserResponse:
    """
    Set a user's is_active to True, is_blocked to False, and reset failed_login_attempts.

    Args:
        user_id (str): The UUID of the user to unblock.
        service (ServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        return service.unblock_user(user_id)
    except UserNotFoundError as exception:
        logger.warning("User not found on unblock — id='{}'.", user_id)

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception


@USERS_ROUTER.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete user")
def delete_user(user_id: str, service: ServiceDep) -> None:
    """
    Permanently remove a user from the database.

    Args:
        user_id (str): The UUID of the user to delete.
        service (ServiceDep): Injected UserService instance.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        service.delete_user(user_id)
    except UserNotFoundError as exception:
        logger.warning("User not found on delete — id='{}'.", user_id)

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception
