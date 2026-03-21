"""
User Schemas

Pydantic models used for request validation and API response serialization.
"""

from __future__ import annotations

from datetime import datetime
from re import Pattern, compile
from typing import ClassVar, Final

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    field_validator,
)

NAME_PATTERN: Final[Pattern[str]] = compile(r"^[A-Za-zÀ-ÿ]+( [A-Za-zÀ-ÿ]+)+$")
PASSWORD_PATTERN: Final[Pattern[str]] = compile(
    r"^(?=.*[A-Z])(?=.*[a-z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,32}$"
)


class UserCreate(BaseModel):
    """
    Payload for creating a new user.
    """

    name: str = Field(
        description="Full name of the user", min_length=1, max_length=255, examples=["Alice Silva"]
    )
    email: EmailStr = Field(description="Email address of the user", examples=["alice@example.com"])
    password: str = Field(
        description=(
            "Password for the user account. "
            "Must be 8-32 characters and contain at least one uppercase letter, "
            "one lowercase letter, one digit, and one special character."
        ),
        min_length=8,
        max_length=32,
        examples=["Secret@123"],
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        """
        Strip whitespace and require at least two words with only letters.

        Args:
            value (str): The raw name value from the request.

        Returns:
            str: The stripped and validated name.

        Raises:
            ValueError: If the name does not match the required pattern.
        """
        value = value.strip()

        if not NAME_PATTERN.match(value):
            raise ValueError(
                "Name must contain at least a first and last name, using letters only."
            )

        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        """
        Strip whitespace and normalize email to lowercase.

        Args:
            value (str): The raw email value from the request.

        Returns:
            str: The normalized lowercase email.
        """
        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        """
        Enforce password complexity rules.

        The password must be 8-32 characters long and contain at least one
        uppercase letter, one lowercase letter, one digit, and one special character.

        Args:
            value (str): The raw password value from the request.

        Returns:
            str: The validated password, unchanged.

        Raises:
            ValueError: If the password does not meet the complexity requirements.
        """
        if not PASSWORD_PATTERN.match(value):
            raise ValueError(
                "Password must be 8-32 characters and contain at least one uppercase letter, "
                "one lowercase letter, one digit, and one special character."
            )

        return value


class UserUpdate(BaseModel):
    """
    Payload for updating an existing user. All fields are optional.
    """

    name: str | None = Field(
        description="Full name of the user",
        default=None,
        min_length=1,
        max_length=255,
        examples=["Alice Silva"],
    )
    email: EmailStr | None = Field(
        description="Email address of the user",
        default=None,
        examples=["alice@example.com"],
    )
    password: str | None = Field(
        description=(
            "Password for the user account. "
            "Must be 8-32 characters and contain at least one uppercase letter, "
            "one lowercase letter, one digit, and one special character."
        ),
        default=None,
        min_length=8,
        max_length=32,
        examples=["NewSecret@456"],
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        """
        Strip whitespace and require at least two words with only letters.

        Args:
            value (str | None): The raw name value from the request, or None if not provided.

        Returns:
            str | None: The stripped and validated name, or None.

        Raises:
            ValueError: If the name is provided but does not match the required pattern.
        """
        if value is None:
            return value

        value = value.strip()

        if not NAME_PATTERN.match(value):
            raise ValueError(
                "Name must contain at least a first and last name, using letters only."
            )

        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        """
        Strip whitespace and normalize email to lowercase.

        Args:
            value (str | None): The raw email value from the request, or None if not provided.

        Returns:
            str | None: The normalized lowercase email, or None.
        """
        if value is None:
            return value

        return value.strip().lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str | None) -> str | None:
        """
        Enforce password complexity rules when a new password is provided.

        The password must be 8-32 characters long and contain at least one
        uppercase letter, one lowercase letter, one digit, and one special character.

        Args:
            value (str | None): The raw password value from the request, or None if not provided.

        Returns:
            str | None: The validated password, unchanged, or None.

        Raises:
            ValueError: If the password is provided but does not meet the complexity requirements.
        """
        if value is None:
            return value

        if not PASSWORD_PATTERN.match(value):
            raise ValueError(
                "Password must be 8-32 characters and contain at least one uppercase letter, "
                "one lowercase letter, one digit, and one special character."
            )

        return value


class UserResponse(BaseModel):
    """
    User representation returned by the API. Password is never exposed.
    """

    id: str = Field(
        description="Unique identifier of the user",
        examples=["123e4567-e89b-12d3-a456-426614174000"],
    )
    name: str = Field(description="Full name of the user", examples=["Alice Silva"])
    email: str = Field(description="Email address of the user", examples=["alice@example.com"])
    is_active: bool = Field(description="Whether the user account is active", examples=[True])
    is_blocked: bool = Field(description="Whether the user account is blocked", examples=[False])
    created_at: datetime = Field(
        description="Timestamp when the user was created", examples=["2024-01-01T12:00:00Z"]
    )
    updated_at: datetime = Field(
        description="Timestamp when the user was last updated", examples=["2024-01-02T15:30:00Z"]
    )

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)


class UserListResponse(BaseModel):
    """
    Paginated list of users.
    """

    total: int = Field(description="Total number of users in the system", examples=[100])
    limit: int = Field(
        description="Maximum number of users returned in this response", examples=[10]
    )
    offset: int = Field(description="Number of users skipped before this response", examples=[0])
    users: list[UserResponse] = Field(description="List of users in this page of results")


class LoginRequest(BaseModel):
    """
    Payload for authenticating a user via email and password.
    """

    email: EmailStr = Field(
        description="Email address of the user",
        examples=["alice@example.com"],
    )
    password: str = Field(
        description="Plain-text password to verify against the stored hash",
        examples=["Secret@123"],
    )
