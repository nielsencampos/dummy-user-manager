"""
Invite Schemas

Pydantic models for the invites with which a user created without a password sets one.
"""

from __future__ import annotations

from datetime import datetime
from typing import Final

from pydantic import BaseModel, Field, field_validator

from .user import PASSWORD_DESCRIPTION, check_password

# A fixed prefix, so a secret scanner can find a leaked invite.
INVITE_PREFIX: Final[str] = "dum_inv_"
# The prefix, then secrets.token_urlsafe(32): 43 characters. Anything longer is not an invite.
INVITE_MAX_LENGTH: Final[int] = len(INVITE_PREFIX) + 43


class InviteResponse(BaseModel):
    """
    A new invite: the only time it is shown.
    """

    invite: str = Field(
        description=(
            f"The invite, to hand to the user. It starts with `{INVITE_PREFIX}`, works once and is "
            "shown only now"
        )
    )
    expires_at: datetime = Field(
        description="Timestamp when the invite stops working", examples=["2026-01-02T12:00:00Z"]
    )


class InviteAccept(BaseModel):
    """
    Payload for setting a password with an invite.
    """

    invite: str = Field(
        description="The invite, as the admin received it", max_length=INVITE_MAX_LENGTH
    )
    password: str = Field(
        description=PASSWORD_DESCRIPTION, min_length=8, max_length=32, examples=["Secret@123"]
    )

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        """
        Enforce password complexity rules.

        Args:
            value (str): The raw password value from the request.

        Returns:
            str: The validated password, unchanged.

        Raises:
            ValueError: If the password does not meet the complexity requirements.
        """
        return check_password(value)
