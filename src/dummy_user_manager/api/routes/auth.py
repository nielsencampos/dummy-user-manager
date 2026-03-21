"""
Auth Routes

HTTP route handlers for authentication endpoints. Delegates logic to UserService.
"""

from __future__ import annotations

from typing import Annotated

from duckdb import DuckDBPyConnection
from fastapi import APIRouter, Depends, HTTPException, status
from loguru import logger

from dummy_user_manager.core import (
    InvalidCredentialsError,
    UserBlockedError,
    UserInactiveError,
)
from dummy_user_manager.db import get_connection
from dummy_user_manager.repositories import UserRepository
from dummy_user_manager.schemas import LoginRequest, UserResponse
from dummy_user_manager.services import UserService

AUTH_ROUTER: APIRouter = APIRouter(tags=["Auth"])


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


@AUTH_ROUTER.post("/login", response_model=UserResponse, summary="Login")
def login(payload: LoginRequest, service: ServiceDep) -> UserResponse:
    """
    Authenticate a user by email and password.

    Returns the user record on success. Blocks the user after MAX_LOGIN_ATTEMPTS
    consecutive wrong passwords.

    Args:
        payload (LoginRequest): Login request body with email and password.
        service (ServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The authenticated user record.

    Raises:
        HTTPException: 401 if the credentials are invalid.
        HTTPException: 403 if the user is blocked or inactive.
    """
    try:
        return service.login(payload.email, payload.password)
    except InvalidCredentialsError as exception:
        logger.warning("Failed login attempt — email='{}'.", payload.email)

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exception)
        ) from exception
    except UserBlockedError as exception:
        logger.warning("Login blocked — id='{}'.", exception.user_id)

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exception)
        ) from exception
    except UserInactiveError as exception:
        logger.warning("Login inactive — id='{}'.", exception.user_id)

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exception)
        ) from exception
