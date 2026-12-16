"""
API Dependencies

Wires the database, the repositories, the services and the Pwned Passwords client, and resolves
the current user from the bearer token.
"""

from __future__ import annotations

from functools import cache
from typing import Annotated, Final

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from loguru import logger

from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import (
    AuthSettings,
    BreachCheckMode,
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
    load_auth_settings,
    load_breach_check_mode,
)
from dummy_user_manager.db import Database
from dummy_user_manager.repositories import (
    InviteRepository,
    PersonalTokenRepository,
    RefreshTokenRepository,
    UserRepository,
)
from dummy_user_manager.schemas import Role, TokenScope, UserResponse
from dummy_user_manager.services import (
    AuthService,
    Identity,
    InviteService,
    PersonalTokenService,
    TokenService,
    UserService,
)

BEARER_CHALLENGE: Final[dict[str, str]] = {"WWW-Authenticate": "Bearer"}

OAUTH2_SCHEME: Final[OAuth2PasswordBearer] = OAuth2PasswordBearer(tokenUrl="/auth/token")


async def get_db(request: Request) -> Database:
    """
    Return the database the lifespan opened. A request holds no connection of its own: the
    repositories borrow one from the pool per unit of work.

    Async, so that the readiness check waits for no thread before its time limit starts.

    Args:
        request (Request): The current request, whose app holds the database.

    Returns:
        Database: The application's database.
    """
    return request.app.state.database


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


DbDep = Annotated[Database, Depends(get_db)]
SettingsDep = Annotated[AuthSettings, Depends(get_auth_settings)]
BreachModeDep = Annotated[BreachCheckMode, Depends(get_breach_check_mode)]
PwnedDep = Annotated[PwnedPasswordsClient, Depends(get_pwned_passwords_client)]


def get_user_service(db: DbDep, pwned: PwnedDep, breach_mode: BreachModeDep) -> UserService:
    """
    Wire a UserService to the database and the breached password check.

    Args:
        db (DbDep): The application's database.
        pwned (PwnedDep): The shared Pwned Passwords client.
        breach_mode (BreachModeDep): The breached password check mode.

    Returns:
        UserService: The service.
    """
    return UserService(
        UserRepository(db), RefreshTokenRepository(db), InviteRepository(db), pwned, breach_mode
    )


UserServiceDep = Annotated[UserService, Depends(get_user_service)]


def get_invite_service(db: DbDep, users: UserServiceDep) -> InviteService:
    """
    Wire an InviteService to the database.

    Args:
        db (DbDep): The application's database.
        users (UserServiceDep): The request's UserService.

    Returns:
        InviteService: The service.
    """
    return InviteService(users, InviteRepository(db))


InviteServiceDep = Annotated[InviteService, Depends(get_invite_service)]


def get_personal_token_service(db: DbDep) -> PersonalTokenService:
    """
    Wire a PersonalTokenService to the database.

    Args:
        db (DbDep): The application's database.

    Returns:
        PersonalTokenService: The service.
    """
    return PersonalTokenService(PersonalTokenRepository(db), UserRepository(db))


PersonalTokenServiceDep = Annotated[PersonalTokenService, Depends(get_personal_token_service)]


def get_auth_service(
    db: DbDep,
    settings: SettingsDep,
    users: UserServiceDep,
    personal_tokens: PersonalTokenServiceDep,
) -> AuthService:
    """
    Wire an AuthService to the database.

    Args:
        db (DbDep): The application's database.
        settings (SettingsDep): The token settings.
        users (UserServiceDep): The request's UserService.
        personal_tokens (PersonalTokenServiceDep): The request's PersonalTokenService.

    Returns:
        AuthService: The service.
    """
    return AuthService(users, TokenService(settings, RefreshTokenRepository(db)), personal_tokens)


AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


def get_identity(
    request: Request, token: Annotated[str, Depends(OAUTH2_SCHEME)], auth: AuthServiceDep
) -> Identity:
    """
    Resolve who is behind the request's bearer token. Every authenticated route goes through here,
    so here a `read` token is held to GET.

    Args:
        request (Request): The current request, for its method.
        token (str): The access or personal token from the Authorization header.
        auth (AuthServiceDep): The request's AuthService.

    Returns:
        Identity: The current user, and the scope of a personal token.

    Raises:
        HTTPException: 401 if the token is invalid, expired or revoked.
        HTTPException: 403 if the user is blocked or inactive, or if a `read` token is used for
            anything but a GET.
    """
    try:
        identity: Identity = auth.authenticate(token)
    except InvalidTokenError as exception:
        logger.warning("Rejected bearer token — reason='{}'.", exception.reason)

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

    if identity.scope == TokenScope.READ and request.method != "GET":
        raise personal_token_denied(identity.user, "This personal token is read-only.")

    return identity


IdentityDep = Annotated[Identity, Depends(get_identity)]


def personal_token_denied(user: UserResponse, detail: str) -> HTTPException:
    """
    Log a request a personal token may not make and build the 403 response.

    Args:
        user (UserResponse): The token's owner.
        detail (str): Why it is refused.

    Returns:
        HTTPException: The 403 to raise.
    """
    logger.warning("Personal token denied — id='{}': {}", user.id, detail)

    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def account_gone(exception: UserNotFoundError) -> HTTPException:
    """
    Log a current user deleted while their own request was running, and build the 401 response, the
    one their token gets from now on.

    Args:
        exception (UserNotFoundError): The domain exception.

    Returns:
        HTTPException: The 401 to raise.
    """
    logger.warning("Current user deleted during the request — id='{}'.", exception.user_id)

    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=str(InvalidTokenError("user deleted during the request")),
        headers=BEARER_CHALLENGE,
    )


def get_current_user(identity: IdentityDep) -> UserResponse:
    """
    Return the current user, who must have logged in: a personal token is refused. This is the
    default for a route; one that a personal token may call says so with CurrentUserOrToken.

    Args:
        identity (IdentityDep): Who sent the request.

    Returns:
        UserResponse: The current user.

    Raises:
        HTTPException: 403 if the request carries a personal token.
    """
    if identity.scope is not None:
        raise personal_token_denied(
            identity.user, "A personal token is not accepted here: log in instead."
        )

    return identity.user


def get_current_user_or_token(identity: IdentityDep) -> UserResponse:
    """
    Return the current user, logged in or behind a personal token whose scope allows the request.

    Args:
        identity (IdentityDep): Who sent the request.

    Returns:
        UserResponse: The current user.
    """
    return identity.user


CurrentUser = Annotated[UserResponse, Depends(get_current_user)]
CurrentUserOrToken = Annotated[UserResponse, Depends(get_current_user_or_token)]


def _ensure_admin(user: UserResponse) -> UserResponse:
    """
    Let only admins through.

    Args:
        user (UserResponse): The current user.

    Returns:
        UserResponse: The current user, an admin.

    Raises:
        HTTPException: 403 if the user is not an admin.
    """
    if user.role != Role.ADMIN:
        logger.warning("Admin route denied — id='{}'.", user.id)

        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required.")

    return user


def require_admin(user: CurrentUser) -> UserResponse:
    """
    Let only logged in admins through.

    Args:
        user (CurrentUser): The current user.

    Returns:
        UserResponse: The current user, an admin.
    """
    return _ensure_admin(user)


def require_admin_or_token(user: CurrentUserOrToken) -> UserResponse:
    """
    Let only admins through, logged in or behind a personal token whose scope allows the request.

    Args:
        user (CurrentUserOrToken): The current user.

    Returns:
        UserResponse: The current user, an admin.
    """
    return _ensure_admin(user)


AdminUser = Annotated[UserResponse, Depends(require_admin)]
AdminUserOrToken = Annotated[UserResponse, Depends(require_admin_or_token)]
