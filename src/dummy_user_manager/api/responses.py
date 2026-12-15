"""
API Responses

The error responses each route declares in the OpenAPI schema.
"""

from __future__ import annotations

from typing import Any, Final

from fastapi import status

from dummy_user_manager.schemas import ErrorResponse, ValidationErrorResponse

INVALID_REQUEST: Final[str] = "The request is invalid"
BREACHED_PASSWORD: Final[str] = (
    "The request is invalid (a list of errors), or the password appears in a data breach (one "
    "message)"
)

# What any route behind CurrentUser, CurrentUserOrToken, AdminUser and AdminUserOrToken may answer.
USER_ERRORS: Final[dict[int, str]] = {
    status.HTTP_401_UNAUTHORIZED: "The bearer token is missing, invalid, expired or revoked",
    status.HTTP_403_FORBIDDEN: (
        "The current user is blocked or inactive, or sent a personal token instead of logging in"
    ),
}
USER_OR_TOKEN_ERRORS: Final[dict[int, str]] = {
    **USER_ERRORS,
    status.HTTP_403_FORBIDDEN: (
        "The current user is blocked or inactive, or their personal token does not allow this"
    ),
}
ADMIN_ERRORS: Final[dict[int, str]] = {
    **USER_ERRORS,
    status.HTTP_403_FORBIDDEN: (
        "The current user is blocked, inactive or not an admin, or sent a personal token instead "
        "of logging in"
    ),
}
ADMIN_OR_TOKEN_ERRORS: Final[dict[int, str]] = {
    **USER_ERRORS,
    status.HTTP_403_FORBIDDEN: (
        "The current user is blocked, inactive or not an admin, or their personal token does not "
        "allow this"
    ),
}


def error_responses(descriptions: dict[int, str]) -> dict[int | str, dict[str, Any]]:
    """
    Build the `responses` of a route from the status codes it may answer.

    Args:
        descriptions (dict[int, str]): What each error status means on this route.

    Returns:
        dict[int | str, dict[str, Any]]: The description and the body's model for each status.
    """
    responses: dict[int | str, dict[str, Any]] = {}

    for code, description in descriptions.items():
        model: Any = ErrorResponse

        if code == status.HTTP_422_UNPROCESSABLE_CONTENT:
            model = (
                ValidationErrorResponse | ErrorResponse
                if description == BREACHED_PASSWORD
                else ValidationErrorResponse
            )

        responses[code] = {"model": model, "description": description}

    return responses
