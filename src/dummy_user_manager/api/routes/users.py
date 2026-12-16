"""
User Routes

HTTP route handlers for the /users endpoints. Delegates business logic to UserService.

Every route needs a bearer token. The /users/me routes serve any user; the others are for
admins only. The ones that take CurrentUserOrToken or AdminUserOrToken also accept a personal
token; the others need a login.
"""

from __future__ import annotations

from typing import Final

from fastapi import APIRouter, HTTPException, Query, status
from loguru import logger

from dummy_user_manager.api.dependencies import (
    AdminUserOrToken,
    CurrentUser,
    CurrentUserOrToken,
    IdentityDep,
    UserServiceDep,
    account_gone,
    personal_token_denied,
)
from dummy_user_manager.api.responses import (
    ADMIN_OR_TOKEN_ERRORS,
    BREACHED_PASSWORD,
    INVALID_REQUEST,
    USER_ERRORS,
    USER_OR_TOKEN_ERRORS,
    error_responses,
)
from dummy_user_manager.core import (
    BreachedPasswordError,
    EmailAlreadyExistsError,
    IncorrectPasswordError,
    LastAdminError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
)
from dummy_user_manager.schemas import (
    PasswordChange,
    ProfileResponse,
    ProfileUpdate,
    UserCreate,
    UserListResponse,
    UserResponse,
    UserUpdate,
)
from dummy_user_manager.services import Identity
from dummy_user_manager.utils import loggable

# Far beyond any list, and small enough for PostgreSQL's OFFSET (a bigint).
MAX_OFFSET: Final[int] = 2**31 - 1

USER_NOT_FOUND: Final[str] = "No user has this ID"
EMAIL_TAKEN: Final[str] = "The email belongs to another user"
LAST_ADMIN: Final[str] = "The user is the last admin who can log in"
EMAIL_TAKEN_OR_LAST_ADMIN: Final[str] = (
    f"{EMAIL_TAKEN}, or the update would demote the last admin who can log in"
)

USERS_ROUTER: APIRouter = APIRouter(prefix="/users", tags=["Users"])


def _not_found(exception: UserNotFoundError, action: str) -> HTTPException:
    """
    Log a missing user and build the 404 response.

    Args:
        exception (UserNotFoundError): The domain exception.
        action (str): What was attempted, for the log.

    Returns:
        HTTPException: The 404 to raise.
    """
    logger.warning("User not found on {} — id={}.", action, loggable(exception.user_id))

    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exception))


def _conflict(exception: EmailAlreadyExistsError | LastAdminError, action: str) -> HTTPException:
    """
    Log a conflict (duplicate email or last admin) and build the 409 response.

    Args:
        exception (EmailAlreadyExistsError | LastAdminError): The domain exception.
        action (str): What was attempted, for the log.

    Returns:
        HTTPException: The 409 to raise.
    """
    # The email was validated; the ID is quoted in the message as it was sent.
    reason: str = (
        str(exception)
        if isinstance(exception, EmailAlreadyExistsError)
        else loggable(str(exception))
    )

    logger.warning("Conflict on {} — {}", action, reason)

    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exception))


def _breached(exception: BreachedPasswordError, action: str) -> HTTPException:
    """
    Log a refused breached password and build the 422 response.

    Args:
        exception (BreachedPasswordError): The domain exception.
        action (str): What was attempted, for the log.

    Returns:
        HTTPException: The 422 to raise.
    """
    logger.warning("Breached password refused on {}.", action)

    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exception))


def _ensure_may_set_password(identity: Identity, password: str | None) -> None:
    """
    Refuse a password sent with a personal token. With a password it chose, whoever has a leaked
    token could log in and outlive its revocation.

    Args:
        identity (Identity): Who sent the request.
        password (str | None): The password in the request, if any.

    Raises:
        HTTPException: 403 if a personal token tries to set a password.
    """
    if identity.scope is not None and password is not None:
        raise personal_token_denied(identity.user, "A personal token cannot set a password.")


# ---------------------------------------------------------------------------
# The current user (any role). Declared before /{user_id} so "me" is not read as an id.
# ---------------------------------------------------------------------------


@USERS_ROUTER.get(
    "/me",
    response_model=ProfileResponse,
    summary="Get my profile",
    description=(
        "Return the current user, with the scope of the personal token the request carries "
        "(`null` after a login)."
    ),
    responses=error_responses(USER_OR_TOKEN_ERRORS),
)
def get_me(user: CurrentUserOrToken, identity: IdentityDep) -> ProfileResponse:
    """
    Return the current user's profile, and what their token may do.

    Args:
        user (CurrentUserOrToken): The user behind the bearer token.
        identity (IdentityDep): Who sent the request, for the scope of a personal token.

    Returns:
        ProfileResponse: The current user and the token's scope.
    """
    return ProfileResponse(**user.model_dump(), token_scope=identity.scope)


@USERS_ROUTER.put(
    "/me",
    response_model=UserResponse,
    summary="Update my profile",
    description=("Change the current user's name, email or both. Only the fields sent change."),
    responses=error_responses(
        {
            **USER_OR_TOKEN_ERRORS,
            status.HTTP_409_CONFLICT: EMAIL_TAKEN,
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def update_me(
    payload: ProfileUpdate, user: CurrentUserOrToken, service: UserServiceDep
) -> UserResponse:
    """
    Update the current user's name and email.

    Args:
        payload (ProfileUpdate): Partial update body; only provided fields are applied.
        user (CurrentUserOrToken): The user behind the bearer token.
        service (UserServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated profile.

    Raises:
        HTTPException: 401 if the user was deleted in the meantime.
        HTTPException: 409 if the new email is already in use.
    """
    try:
        return service.update_profile(user.id, payload)
    except UserNotFoundError as exception:
        raise account_gone(exception) from exception
    except EmailAlreadyExistsError as exception:
        raise _conflict(exception, "profile update") from exception


@USERS_ROUTER.put(
    "/me/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change my password",
    description=(
        "Change the current user's password, which needs the current one. Every refresh token of "
        "the user is revoked; personal tokens keep working. A personal token cannot call this."
    ),
    responses=error_responses(
        {
            status.HTTP_400_BAD_REQUEST: "The current password is wrong",
            **USER_ERRORS,
            status.HTTP_422_UNPROCESSABLE_CONTENT: BREACHED_PASSWORD,
        }
    ),
)
def change_my_password(payload: PasswordChange, user: CurrentUser, service: UserServiceDep) -> None:
    """
    Change the current user's password. Every refresh token of the user is revoked.

    Args:
        payload (PasswordChange): The current and the new password.
        user (CurrentUser): The user behind the bearer token.
        service (UserServiceDep): Injected UserService instance.

    Raises:
        HTTPException: 400 if the current password is wrong.
        HTTPException: 401 if the user was deleted in the meantime.
        HTTPException: 403 if the user was blocked or inactivated in the meantime.
        HTTPException: 422 if the new password appears in a data breach.
    """
    try:
        service.change_password(user.id, payload)
    except IncorrectPasswordError as exception:
        logger.warning("Wrong current password on password change — id='{}'.", user.id)

        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exception)
        ) from exception
    except UserNotFoundError as exception:
        raise account_gone(exception) from exception
    except (UserBlockedError, UserInactiveError) as exception:
        logger.warning("Password change denied — id='{}': {}", exception.user_id, exception)

        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail=str(exception)
        ) from exception
    except BreachedPasswordError as exception:
        raise _breached(exception, "password change") from exception


# ---------------------------------------------------------------------------
# Admin only.
# ---------------------------------------------------------------------------


@USERS_ROUTER.get(
    "",
    response_model=UserListResponse,
    summary="List users",
    description=(
        "List users, oldest first, a page at a time. The filters combine, and `name` and `email` "
        "match any part of the text, in any case. Admins only."
    ),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def list_users(
    _: AdminUserOrToken,
    service: UserServiceDep,
    limit: int = Query(default=20, ge=1, le=100, description="Number of records to return"),
    offset: int = Query(default=0, ge=0, le=MAX_OFFSET, description="Number of records to skip"),
    name: str | None = Query(default=None, description="Filter by name (partial match)"),
    email: str | None = Query(default=None, description="Filter by email (partial match)"),
    is_active: bool | None = Query(default=None, description="Filter by active status"),
) -> UserListResponse:
    """
    Return a paginated list of users with optional filters.

    Args:
        _ (AdminUserOrToken): The current user, required to be an admin.
        service (UserServiceDep): Injected UserService instance.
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


@USERS_ROUTER.get(
    "/{user_id}",
    response_model=UserResponse,
    summary="Get user by ID",
    description=("Return one user. Admins only."),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_404_NOT_FOUND: USER_NOT_FOUND,
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def get_user(user_id: str, _: AdminUserOrToken, service: UserServiceDep) -> UserResponse:
    """
    Return a single user by their UUID.

    Args:
        user_id (str): The UUID of the user to retrieve.
        _ (AdminUserOrToken): The current user, required to be an admin.
        service (UserServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The matching user record.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        return service.get_user(user_id)
    except UserNotFoundError as exception:
        raise _not_found(exception, "get") from exception


@USERS_ROUTER.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create user",
    description=(
        "Create a user, with the `user` role unless the request says otherwise. Without a password "
        "the user is pending: they cannot log in until they set one with an invite, which an admin "
        "asks for at `/users/{user_id}/invite`. A personal token can only create a user without a "
        "password. Admins only."
    ),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_409_CONFLICT: EMAIL_TAKEN,
            status.HTTP_422_UNPROCESSABLE_CONTENT: BREACHED_PASSWORD,
        }
    ),
)
def create_user(
    payload: UserCreate, _: AdminUserOrToken, identity: IdentityDep, service: UserServiceDep
) -> UserResponse:
    """
    Create a new user. Returns 409 if the email is already in use.

    Args:
        payload (UserCreate): Validated request body with name, email, role and maybe a password.
        _ (AdminUserOrToken): The current user, required to be an admin.
        identity (IdentityDep): Who sent the request, to tell a personal token from a login.
        service (UserServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The newly created user record.

    Raises:
        HTTPException: 403 if a personal token tries to set a password.
        HTTPException: 409 if the email is already registered.
        HTTPException: 422 if the password appears in a data breach.
    """
    _ensure_may_set_password(identity, payload.password)

    try:
        return service.create_user(payload)
    except EmailAlreadyExistsError as exception:
        raise _conflict(exception, "create") from exception
    except BreachedPasswordError as exception:
        raise _breached(exception, "create") from exception


@USERS_ROUTER.put(
    "/{user_id}",
    response_model=UserResponse,
    summary="Update user",
    description=(
        "Change a user's name, email, password, role or any of them. Only the fields sent change. "
        "A new password revokes every refresh token of the user, cancels their invite, and cannot "
        "be set with a personal token. Admins only."
    ),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_404_NOT_FOUND: USER_NOT_FOUND,
            status.HTTP_409_CONFLICT: EMAIL_TAKEN_OR_LAST_ADMIN,
            status.HTTP_422_UNPROCESSABLE_CONTENT: BREACHED_PASSWORD,
        }
    ),
)
def update_user(
    user_id: str,
    payload: UserUpdate,
    _: AdminUserOrToken,
    identity: IdentityDep,
    service: UserServiceDep,
) -> UserResponse:
    """
    Update one or more fields of an existing user, role included.

    Args:
        user_id (str): The UUID of the user to update.
        payload (UserUpdate): Partial update body; only provided fields are applied.
        _ (AdminUserOrToken): The current user, required to be an admin.
        identity (IdentityDep): Who sent the request, to tell a personal token from a login.
        service (UserServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record.

    Raises:
        HTTPException: 403 if a personal token tries to set a password.
        HTTPException: 404 if the user does not exist.
        HTTPException: 409 if the new email is already in use, or the update would demote the
            last usable admin.
        HTTPException: 422 if the new password appears in a data breach.
    """
    _ensure_may_set_password(identity, payload.password)

    try:
        return service.update_user(user_id, payload)
    except UserNotFoundError as exception:
        raise _not_found(exception, "update") from exception
    except (EmailAlreadyExistsError, LastAdminError) as exception:
        raise _conflict(exception, "update") from exception
    except BreachedPasswordError as exception:
        raise _breached(exception, "update") from exception


@USERS_ROUTER.patch(
    "/{user_id}/inactivate",
    response_model=UserResponse,
    summary="Inactivate user",
    description=(
        "Stop a user from logging in, without deleting them. Their refresh tokens are revoked and "
        "their access tokens stop working, and their invite is cancelled. Admins only."
    ),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_404_NOT_FOUND: USER_NOT_FOUND,
            status.HTTP_409_CONFLICT: LAST_ADMIN,
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def inactivate_user(user_id: str, _: AdminUserOrToken, service: UserServiceDep) -> UserResponse:
    """
    Set a user's is_active flag to False without deleting the record.

    Args:
        user_id (str): The UUID of the user to inactivate.
        _ (AdminUserOrToken): The current user, required to be an admin.
        service (UserServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record with is_active set to False.

    Raises:
        HTTPException: 404 if the user does not exist.
        HTTPException: 409 if the user is the last usable admin.
    """
    try:
        return service.inactivate_user(user_id)
    except UserNotFoundError as exception:
        raise _not_found(exception, "inactivate") from exception
    except LastAdminError as exception:
        raise _conflict(exception, "inactivate") from exception


@USERS_ROUTER.patch(
    "/{user_id}/reactivate",
    response_model=UserResponse,
    summary="Reactivate user",
    description=(
        "Make a user active and not blocked, and reset their failed login count. Admins only."
    ),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_404_NOT_FOUND: USER_NOT_FOUND,
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def reactivate_user(user_id: str, _: AdminUserOrToken, service: UserServiceDep) -> UserResponse:
    """
    Set a user's is_active to True, is_blocked to False, and reset failed_login_attempts.

    Args:
        user_id (str): The UUID of the user to reactivate.
        _ (AdminUserOrToken): The current user, required to be an admin.
        service (UserServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        return service.reactivate_user(user_id)
    except UserNotFoundError as exception:
        raise _not_found(exception, "reactivate") from exception


@USERS_ROUTER.patch(
    "/{user_id}/unblock",
    response_model=UserResponse,
    summary="Unblock user",
    description=(
        "Lift the block that too many wrong passwords caused. It does the same as reactivate: the "
        "user ends up active, not blocked and with no failed logins. Admins only."
    ),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_404_NOT_FOUND: USER_NOT_FOUND,
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def unblock_user(user_id: str, _: AdminUserOrToken, service: UserServiceDep) -> UserResponse:
    """
    Set a user's is_active to True, is_blocked to False, and reset failed_login_attempts.

    Args:
        user_id (str): The UUID of the user to unblock.
        _ (AdminUserOrToken): The current user, required to be an admin.
        service (UserServiceDep): Injected UserService instance.

    Returns:
        UserResponse: The updated user record.

    Raises:
        HTTPException: 404 if the user does not exist.
    """
    try:
        return service.unblock_user(user_id)
    except UserNotFoundError as exception:
        raise _not_found(exception, "unblock") from exception


@USERS_ROUTER.delete(
    "/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete user",
    description=("Delete a user and all their tokens for good. Admins only."),
    responses=error_responses(
        {
            **ADMIN_OR_TOKEN_ERRORS,
            status.HTTP_404_NOT_FOUND: USER_NOT_FOUND,
            status.HTTP_409_CONFLICT: LAST_ADMIN,
            status.HTTP_422_UNPROCESSABLE_CONTENT: INVALID_REQUEST,
        }
    ),
)
def delete_user(user_id: str, _: AdminUserOrToken, service: UserServiceDep) -> None:
    """
    Permanently remove a user and all their tokens from the database.

    Args:
        user_id (str): The UUID of the user to delete.
        _ (AdminUserOrToken): The current user, required to be an admin.
        service (UserServiceDep): Injected UserService instance.

    Raises:
        HTTPException: 404 if the user does not exist.
        HTTPException: 409 if the user is the last usable admin.
    """
    try:
        service.delete_user(user_id)
    except UserNotFoundError as exception:
        raise _not_found(exception, "delete") from exception
    except LastAdminError as exception:
        raise _conflict(exception, "delete") from exception
