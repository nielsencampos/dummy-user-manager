"""
Personal Token Routes

HTTP route handlers for the current user's personal access tokens. Every one needs a login: a
personal token that could create another would outlive its own revocation.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from loguru import logger

from dummy_user_manager.api.dependencies import (
    CurrentUser,
    PersonalTokenServiceDep,
    account_gone,
)
from dummy_user_manager.api.responses import INVALID_REQUEST, USER_ERRORS, error_responses
from dummy_user_manager.core import (
    PersonalTokenLimitError,
    PersonalTokenNotFoundError,
    UserNotFoundError,
)
from dummy_user_manager.schemas import (
    PersonalTokenCreate,
    PersonalTokenCreated,
    PersonalTokenListResponse,
)

PERSONAL_TOKENS_ROUTER: APIRouter = APIRouter(prefix="/users/me/tokens", tags=["Personal tokens"])


@PERSONAL_TOKENS_ROUTER.get(
    "",
    response_model=PersonalTokenListResponse,
    summary="List my personal tokens",
    description=(
        "List the current user's personal tokens, oldest first, without the tokens themselves. "
        "Expired ones are included; revoked ones are not. A personal token cannot call this."
    ),
    responses=error_responses(USER_ERRORS),
)
def list_my_tokens(
    user: CurrentUser, service: PersonalTokenServiceDep
) -> PersonalTokenListResponse:
    """
    Return the current user's personal tokens.

    Args:
        user (CurrentUser): The user behind the access token.
        service (PersonalTokenServiceDep): Injected PersonalTokenService instance.

    Returns:
        PersonalTokenListResponse: The tokens that were not revoked.
    """
    return service.list_tokens(user.id)


@PERSONAL_TOKENS_ROUTER.post(
    "",
    response_model=PersonalTokenCreated,
    status_code=status.HTTP_201_CREATED,
    summary="Create a personal token",
    description=(
        "Create a personal token for a program to use instead of a login, and show it this one "
        "time. The user's expired and revoked tokens are deleted. A personal token cannot call "
        "this."
    ),
    responses=error_responses(
        {
            **USER_ERRORS,
            status.HTTP_409_CONFLICT: "The user already has the maximum number of personal tokens",
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def create_my_token(
    payload: PersonalTokenCreate, user: CurrentUser, service: PersonalTokenServiceDep
) -> PersonalTokenCreated:
    """
    Create a personal token for the current user.

    Args:
        payload (PersonalTokenCreate): The name, the scope and the lifetime.
        user (CurrentUser): The user behind the access token.
        service (PersonalTokenServiceDep): Injected PersonalTokenService instance.

    Returns:
        PersonalTokenCreated: The token, shown this one time.

    Raises:
        HTTPException: 401 if the user was deleted in the meantime.
        HTTPException: 409 if the user has too many usable tokens.
    """
    try:
        return service.create(user.id, payload)
    except UserNotFoundError as exception:
        raise account_gone(exception) from exception
    except PersonalTokenLimitError as exception:
        logger.warning("Personal token limit reached — id='{}'.", user.id)

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exception)
        ) from exception


@PERSONAL_TOKENS_ROUTER.delete(
    "/{token_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke a personal token",
    description=(
        "Revoke one of the current user's personal tokens, which stops working at once. A personal "
        "token cannot call this."
    ),
    responses=error_responses(
        {
            **USER_ERRORS,
            status.HTTP_404_NOT_FOUND: "The current user has no personal token with this ID",
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def revoke_my_token(token_id: str, user: CurrentUser, service: PersonalTokenServiceDep) -> None:
    """
    Revoke one of the current user's personal tokens.

    Args:
        token_id (str): The UUID of the token.
        user (CurrentUser): The user behind the access token.
        service (PersonalTokenServiceDep): Injected PersonalTokenService instance.

    Raises:
        HTTPException: 404 if the user has no such token, whether or not someone else does.
    """
    try:
        service.revoke(user.id, token_id)
    except PersonalTokenNotFoundError as exception:
        logger.warning("Personal token not found — id='{}'.", user.id)

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception
