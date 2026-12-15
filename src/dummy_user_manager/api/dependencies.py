"""
API Dependencies

Wires a request's database connection (borrowed from the pool), repositories, services and the
Pwned Passwords client, and resolves the current user from the bearer token.
"""

from __future__ import annotations

from collections.abc import Iterator
from functools import cache
from typing import Annotated, Any, Final

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from loguru import logger
from psycopg import Connection
from psycopg_pool import ConnectionPool

from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import (
    AuthSettings,
    BreachCheckMode,
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
    load_auth_settings,
    load_breach_check_mode,
)
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import Role, UserResponse
from dummy_user_manager.services import AuthService, TokenService, UserService

BEARER_CHALLENGE: Final[dict[str, str]] = {"WWW-Authenticate": "Bearer"}

OAUTH2_SCHEME: Final[OAuth2PasswordBearer] = OAuth2PasswordBearer(tokenUrl="/auth/token")


def get_db(request: Request) -> Iterator[Connection[Any]]:
    """
    Borrow a connection from the pool the lifespan opened, for one request, and give it back
    afterwards (rolled back first, if the request left a transaction open).

    Args:
        request (Request): The current request, whose app holds the pool.

    Yields:
        Connection[Any]: The request's connection, in autocommit.
    """
    pool: ConnectionPool = request.app.state.pool

    with pool.connection() as connection:
        yield connection


@cache
def get_auth_settings() -> AuthSettings:
    """
    Read the token settings once; they were already validated at startup.

    Returns:
        AuthSettings: The signing key and token lifetimes.
    """
    return load_auth_settings()


@cache
def get_breach_check_mode() -> BreachCheckMode:
    """
    Read BREACHED_PASSWORD_CHECK once; it was already validated at startup.

    Returns:
        BreachCheckMode: The breached password check mode.
    """
    return load_breach_check_mode()


@cache
def get_pwned_passwords_client() -> PwnedPasswordsClient:
    """
    Build the Pwned Passwords client once, so its connections are reused across requests.

    Returns:
        PwnedPasswordsClient: The shared client.
    """
    return PwnedPasswordsClient()


DbDep = Annotated[Connection[Any], Depends(get_db)]
SettingsDep = Annotated[AuthSettings, Depends(get_auth_settings)]
BreachModeDep = Annotated[BreachCheckMode, Depends(get_breach_check_mode)]
PwnedDep = Annotated[PwnedPasswordsClient, Depends(get_pwned_passwords_client)]


def get_user_service(db: DbDep, pwned: PwnedDep, breach_mode: BreachModeDep) -> UserService:
    """
    Wire a UserService to the request's connection and the breached password check.

    Args:
        db (DbDep): The request's database connection.
        pwned (PwnedDep): The shared Pwned Passwords client.
        breach_mode (BreachModeDep): The breached password check mode.

    Returns:
        UserService: The service.
    """
    return UserService(UserRepository(db), RefreshTokenRepository(db), pwned, breach_mode)


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


def get_auth_service(db: DbDep, settings: SettingsDep, users: UserServiceDep) -> AuthService:
    """
    Wire an AuthService to the request's connection.

    Args:
        db (DbDep): The request's database connection.
        settings (SettingsDep): The token settings.
        users (UserServiceDep): The request's UserService.

    Returns:
        AuthService: The service.
    """
    return AuthService(users, TokenService(settings, RefreshTokenRepository(db)))


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_current_user(
    token: Annotated[str, Depends(OAUTH2_SCHEME)], auth: AuthServiceDep
) -> UserResponse:
    """
    Resolve the user behind the request's bearer token.

    Args:
        token (str): The access token from the Authorization header.
        auth (AuthServiceDep): The request's AuthService.

    Returns:
        UserResponse: The current user.

    Raises:
        HTTPException: 401 if the token is invalid or expired.
        HTTPException: 403 if the user is blocked or inactive.
    """
    try:
        return auth.authenticate(token)
    except InvalidTokenError as exception:
        logger.warning("Rejected access token — reason='{}'.", exception.reason)

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exception),
            headers=BEARER_CHALLENGE,
        ) from exception
    except (UserBlockedError, UserInactiveError) as exception:
        logger.warning("Access denied — id='{}': {}", exception.user_id, exception)

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exception)
        ) from exception


CurrentUser = Annotated[UserResponse, Depends(get_current_user)]


def require_admin(user: CurrentUser) -> UserResponse:
    """
    Let only admins through.

    Args:
        user (CurrentUser): The current user.

    Returns:
        UserResponse: The current user, an admin.

    Raises:
        HTTPException: 403 if the user is not an admin.
    """
    if user.role != Role.ADMIN:
        logger.warning("Admin route denied — id='{}'.", user.id)

        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required.")

    return user


AdminUser = Annotated[UserResponse, Depends(require_admin)]
