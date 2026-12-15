"""
Personal Token Schemas

Pydantic models for personal access tokens, and the shape of the token itself.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from re import Pattern, compile
from typing import Annotated, Final

from pydantic import BaseModel, Field, StringConstraints, field_validator

# A fixed prefix, so a secret scanner can find a leaked token and the API can tell one from a JWT.
PERSONAL_TOKEN_PREFIX: Final[str] = "dum_pat_"
# The prefix, then secrets.token_urlsafe(32): 43 characters.
PERSONAL_TOKEN_PATTERN: Final[Pattern[str]] = compile(
    rf"{PERSONAL_TOKEN_PREFIX}[A-Za-z0-9_-]{{43}}"
)
DEFAULT_LIFETIME_DAYS: Final[int] = 90
MAX_LIFETIME_DAYS: Final[int] = 365
MAX_TOKEN_NAME_LENGTH: Final[int] = 100
CONTROL_CHARACTERS: Final[Pattern[str]] = compile(r"[\x00-\x1f\x7f-\x9f]")


class TokenScope(StrEnum):
    """
    What a personal token may do: `read` only sends GET requests, `read:write` any method.
    """

    READ = "read"
    READ_WRITE = "read:write"


class PersonalTokenCreate(BaseModel):
    """
    Payload for creating a personal access token.
    """

    name: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TOKEN_NAME_LENGTH),
    ] = Field(description="What the token is for", examples=["MCP server"])
    scope: TokenScope = Field(
        description="`read` allows only GET requests; `read:write` also allows changes",
        default=TokenScope.READ,
        examples=["read"],
    )
    expires_in_days: int = Field(
        description="Days until the token expires",
        default=DEFAULT_LIFETIME_DAYS,
        ge=1,
        le=MAX_LIFETIME_DAYS,
        examples=[90],
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """
        Refuse control characters: a NUL cannot be stored, and the others have no use in a name.

        Args:
            value (str): The stripped name.

        Returns:
            str: The name, unchanged.

        Raises:
            ValueError: If the name has a control character.
        """
        if CONTROL_CHARACTERS.search(value):
            raise ValueError("Name must not contain control characters.")

        return value


class PersonalTokenResponse(BaseModel):
    """
    A personal access token as its owner sees it. The token itself is never part of it.
    """

    id: str = Field(
        description="Unique identifier of the token",
        examples=["123e4567-e89b-12d3-a456-426614174000"],
    )
    name: str = Field(description="What the token is for", examples=["MCP server"])
    scope: TokenScope = Field(description="What the token may do", examples=["read"])
    created_at: datetime = Field(
        description="Timestamp when the token was created", examples=["2026-01-01T12:00:00Z"]
    )
    expires_at: datetime = Field(
        description="Timestamp when the token stops working", examples=["2026-04-01T12:00:00Z"]
    )
    last_used_at: datetime | None = Field(
        description="Timestamp of the last use, up to 5 minutes behind; null if never used",
        examples=["2026-01-02T15:30:00Z"],
    )


class PersonalTokenCreated(PersonalTokenResponse):
    """
    A new personal access token, with the token itself: the only time it is shown.
    """

    token: str = Field(
        description=(
            f"The token, to send as `Authorization: Bearer`. It starts with "
            f"`{PERSONAL_TOKEN_PREFIX}` and is shown only once"
        )
    )


class PersonalTokenListResponse(BaseModel):
    """
    The personal access tokens of the current user.
    """

    tokens: list[PersonalTokenResponse] = Field(
        description="The tokens that were not revoked, oldest first; expired ones are included"
    )
