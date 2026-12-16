"""
Invite Routes

HTTP route handlers for invites: an admin asks for one, and the user it is for sets their password
with it. Creating one needs a login, since an invite is as good as a password; accepting one is
public.
"""

from __future__ import annotations

from typing import Final

from fastapi import APIRouter, HTTPException, status
from loguru import logger

from dummy_user_manager.api.dependencies import AdminUser, InviteServiceDep
from dummy_user_manager.api.responses import (
    ADMIN_ERRORS,
    BREACHED_PASSWORD,
    INVALID_REQUEST,
    error_responses,
)
from dummy_user_manager.core import (
    BreachedPasswordError,
    InvalidInviteError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
    UserNotPendingError,
)
from dummy_user_manager.schemas import InviteAccept, InviteResponse
from dummy_user_manager.utils import loggable

INVITES_ROUTER: Final[APIRouter] = APIRouter(tags=["Invites"])


@INVITES_ROUTER.post(
    "/users/{user_id}/invite",
    response_model=InviteResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create an invite",
    description=(
        "Create an invite for a user without a password, and show it this one time. It works once, "
        "for 24 hours, and replaces the one the user had. Admins only, and not with a personal "
        "token."
    ),
    responses=error_responses(
        {
            **ADMIN_ERRORS,
            status.HTTP_404_NOT_FOUND: "No user has this ID",
            status.HTTP_409_CONFLICT: "The user already has a password, or is blocked or inactive",
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def create_invite(user_id: str, _: AdminUser, service: InviteServiceDep) -> InviteResponse:
    """
    Create an invite for a pending user.

    Args:
        user_id (str): The UUID of the user.
        _ (AdminUser): The current user, required to be a logged in admin.
        service (InviteServiceDep): Injected InviteService instance.

    Returns:
        InviteResponse: The invite, shown this one time.

    Raises:
        HTTPException: 404 if the user does not exist.
        HTTPException: 409 if the user already has a password, or is blocked or inactive.
    """
    try:
        return service.create(user_id)
    except UserNotFoundError as exception:
        logger.warning("User not found on invite — id={}.", loggable(exception.user_id))

        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exception)
        ) from exception
    except (UserNotPendingError, UserBlockedError, UserInactiveError) as exception:
        logger.warning(
            "Conflict on invite — id={}: {}",
            loggable(exception.user_id),
            loggable(str(exception)),
        )

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exception)
        ) from exception


@INVITES_ROUTER.post(
    "/auth/accept-invite",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Accept an invite",
    description=(
        "Set a password with an invite, then log in as usual. Every invite that does not work gets "
        "the same answer. A password that is refused does not spend the invite."
    ),
    responses=error_responses(
        {
            status.HTTP_400_BAD_REQUEST: (
                "The invite is unknown, expired, already used, replaced or cancelled"
            ),
            status.HTTP_422_UNPROCESSABLE_CONTENT: BREACHED_PASSWORD,
        }
    ),
)
def accept_invite(payload: InviteAccept, service: InviteServiceDep) -> None:
    """
    Set the password of the invite's user.

    Args:
        payload (InviteAccept): The invite and the new password.
        service (InviteServiceDep): Injected InviteService instance.

    Raises:
        HTTPException: 400 if the invite does not work, whatever the reason.
        HTTPException: 422 if the password appears in a data breach.
    """
    try:
        service.accept(payload)
    except InvalidInviteError as exception:
        logger.warning("Rejected invite — reason='{}'.", exception.reason)

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exception)
        ) from exception
    except BreachedPasswordError as exception:
        logger.warning("Breached password refused on invite.")

        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exception)
        ) from exception
