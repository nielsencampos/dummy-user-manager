"""
Auth Routes

HTTP route handlers for login (OAuth2 password flow), token refresh and logout. Delegates logic
to AuthService.
"""

from __future__ import annotations

from typing import Annotated, Final

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from loguru import logger

from dummy_user_manager.api.dependencies import BEARER_CHALLENGE, AuthServiceDep
from dummy_user_manager.api.responses import INVALID_REQUEST, error_responses
from dummy_user_manager.core import (
    InvalidCredentialsError,
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
)
from dummy_user_manager.schemas import RefreshTokenRequest, TokenResponse

# The longest valid email; a longer username is cut to this before it is logged.
MAX_LOGGED_EMAIL_LENGTH: Final[int] = 254

AUTH_ROUTER: APIRouter = APIRouter(prefix="/auth", tags=["Auth"])


@AUTH_ROUTER.post(
    "/token",
    response_model=TokenResponse,
    summary="Login",
    description=(
        "Log in with the email (as `username`) and the password, in an OAuth2 password form, and "
        "get an access token and a refresh token. Too many consecutive wrong passwords block the "
        "user, unless that would leave no admin able to log in."
    ),
    responses=error_responses(
        {
            status.HTTP_401_UNAUTHORIZED: "The email is unknown or the password is wrong",
            status.HTTP_403_FORBIDDEN: "The password is right, but the user is blocked or inactive",
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def login(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], auth: AuthServiceDep
) -> TokenResponse:
    """
    Authenticate with email (as `username`) and password, and get an access and a refresh token.

    Blocks the user after MAX_LOGIN_ATTEMPTS consecutive wrong passwords, unless they are the last
    usable admin.

    Args:
        form (OAuth2PasswordRequestForm): Form fields `username` (the email) and `password`.
        auth (AuthServiceDep): Injected AuthService instance.

    Returns:
        TokenResponse: The access token, the refresh token and the access token lifetime.

    Raises:
        HTTPException: 401 if the email is unknown or the password is wrong, whatever the state
            of the user.
        HTTPException: 403 if the password is right and the user is blocked or inactive.
    """
    try:
        return auth.login(form.username, form.password)
    except InvalidCredentialsError as exception:
        # repr() escapes line breaks, so a crafted username cannot forge log lines.
        logger.warning(
            "Failed login attempt — email={}.", repr(form.username[:MAX_LOGGED_EMAIL_LENGTH])
        )

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exception),
            headers=BEARER_CHALLENGE,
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


@AUTH_ROUTER.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Refresh tokens",
    description=(
        "Exchange a refresh token for a new pair. Each refresh token works once: using it again "
        "revokes every refresh token of the user."
    ),
    responses=error_responses(
        {
            status.HTTP_401_UNAUTHORIZED: (
                "The refresh token is unknown, revoked, already used or expired"
            ),
            status.HTTP_403_FORBIDDEN: "The user is blocked or inactive",
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def refresh(payload: RefreshTokenRequest, auth: AuthServiceDep) -> TokenResponse:
    """
    Exchange a refresh token for a new pair. The refresh token sent stops working.

    Args:
        payload (RefreshTokenRequest): Body with the refresh token.
        auth (AuthServiceDep): Injected AuthService instance.

    Returns:
        TokenResponse: The new access and refresh tokens.

    Raises:
        HTTPException: 401 if the refresh token is unknown, revoked, reused or expired.
        HTTPException: 403 if the user is blocked or inactive.
    """
    try:
        return auth.refresh(payload.refresh_token)
    except InvalidTokenError as exception:
        logger.warning("Rejected refresh token — reason='{}'.", exception.reason)

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exception),
            headers=BEARER_CHALLENGE,
        ) from exception
    except (UserBlockedError, UserInactiveError) as exception:
        logger.warning("Refresh denied — id='{}': {}", exception.user_id, exception)

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exception)
        ) from exception


@AUTH_ROUTER.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Logout",
    description=(
        "Revoke a refresh token. The answer is the same whether or not the token was valid. The "
        "access token keeps working until it expires."
    ),
    responses=error_responses({status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST}),
)
def logout(payload: RefreshTokenRequest, auth: AuthServiceDep) -> None:
    """
    Revoke a refresh token. Always answers 204, whether or not the token was valid.

    Args:
        payload (RefreshTokenRequest): Body with the refresh token.
        auth (AuthServiceDep): Injected AuthService instance.
    """
    auth.logout(payload.refresh_token)
