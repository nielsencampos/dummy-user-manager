"""
User Schemas

Pydantic models used for request validation and API response serialization.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from re import Pattern, compile
from typing import Annotated, Any, ClassVar, Final, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    TypeAdapter,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    field_validator,
)

from .personal_token import TokenScope

# ASCII and Latin-1 letters (accents): À-Ö, Ø-ö and ø-ÿ, so × (U+00D7) and ÷ (U+00F7), which sit
# between them, are not taken for letters.
NAME_LETTER: Final[str] = "[A-Za-zÀ-ÖØ-öø-ÿ]"
NAME_PATTERN: Final[Pattern[str]] = compile(rf"^{NAME_LETTER}+( {NAME_LETTER}+)+$")
PASSWORD_PATTERN: Final[Pattern[str]] = compile(
    # \Z, since `$` also matches before a final line break.
    r"^(?=.*[A-Z])(?=.*[a-z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,32}\Z"
)
# bcrypt only reads 72 bytes and bcrypt 5 refuses longer input, so 32 characters must also fit
# in 72 bytes once encoded (an accented letter takes 2 bytes, an emoji 4).
MAX_PASSWORD_BYTES: Final[int] = 72
# Refresh tokens are secrets.token_urlsafe(48): 64 characters. Anything longer is not one.
REFRESH_TOKEN_MAX_LENGTH: Final[int] = 64
PASSWORD_RULES: Final[str] = (
    "Password must be 8-32 characters (at most 72 bytes in UTF-8) and contain at least one "
    "uppercase letter, one lowercase letter, one digit, and one special character."
)
PASSWORD_DESCRIPTION: Final[str] = (
    "Password for the user account. Must be 8-32 characters (at most 72 bytes in UTF-8) and "
    "contain at least one uppercase letter, one lowercase letter, one digit, and one special "
    "character."
)


class Role(StrEnum):
    """
    What a user may do: an admin manages every user, a user only their own profile.
    """

    ADMIN = "admin"
    USER = "user"


def check_email(value: Any, handler: ValidatorFunctionWrapHandler) -> str:
    """
    Validate an email address as EmailStr does, with one message for every address it refuses:
    the library's own messages quote characters of the rejected input.

    Args:
        value (Any): The raw email.
        handler (ValidatorFunctionWrapHandler): EmailStr's validation.

    Returns:
        str: The validated email.

    Raises:
        ValueError: If the text is not a valid email address.
        pydantic.ValidationError: If the value is not text.
    """
    try:
        return handler(value)
    except ValidationError as exception:
        if exception.errors()[0]["type"] != "value_error":
            raise

        raise ValueError("Email must be a valid email address.") from None


Email = Annotated[EmailStr, WrapValidator(check_email)]
EMAIL_ADAPTER: Final[TypeAdapter[str]] = TypeAdapter(Email)


def stored_email(value: str) -> str | None:
    """
    Give the form in which an email is stored when a user is created with it.

    Args:
        value (str): The email, as someone typed it.

    Returns:
        str | None: The normalized lowercase email, or None when it is not a valid one.
    """
    try:
        return EMAIL_ADAPTER.validate_python(value).strip().lower()
    except ValidationError:
        return None


def check_name(value: str) -> str:
    """
    Strip whitespace and require at least a first and last name, letters only.

    Args:
        value (str): The raw name.

    Returns:
        str: The stripped name.

    Raises:
        ValueError: If the name does not match the required pattern.
    """
    value = value.strip()

    if not NAME_PATTERN.match(value):
        raise ValueError("Name must contain at least a first and last name, using letters only.")

    return value


def check_password(value: str) -> str:
    """
    Enforce the password complexity rules and the bcrypt limit of 72 bytes.

    Args:
        value (str): The plain-text password.

    Returns:
        str: The password, unchanged.

    Raises:
        ValueError: If the password does not meet the complexity requirements or is longer than
            72 bytes in UTF-8.
    """
    if not PASSWORD_PATTERN.match(value) or len(value.encode()) > MAX_PASSWORD_BYTES:
        raise ValueError(PASSWORD_RULES)

    return value


class UserCreate(BaseModel):
    """
    Payload for creating a new user (admin only). Without a password the user is pending until they
    set one with an invite.
    """

    name: str = Field(
        description="Full name of the user", min_length=1, max_length=255, examples=["Alice Silva"]
    )
    email: Email = Field(description="Email address of the user", examples=["alice@example.com"])
    password: str | None = Field(
        description=(
            f"{PASSWORD_DESCRIPTION} Without one the user is pending: they set it with an invite"
        ),
        default=None,
        min_length=8,
        max_length=32,
        examples=["Secret@123"],
    )
    role: Role = Field(description="Role of the user", default=Role.USER, examples=["user"])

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
        return check_name(value)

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
    def validate_password(cls, value: str | None) -> str | None:
        """
        Enforce password complexity rules when a password is sent.

        Args:
            value (str | None): The raw password value from the request, or None without one.

        Returns:
            str | None: The validated password, unchanged, or None.

        Raises:
            ValueError: If the password does not meet the complexity requirements.
        """
        return None if value is None else check_password(value)


class ProfileUpdate(BaseModel):
    """
    Payload for a user updating their own profile. All fields are optional.
    """

    name: str | None = Field(
        description="Full name of the user",
        default=None,
        min_length=1,
        max_length=255,
        examples=["Alice Silva"],
    )
    email: Email | None = Field(
        description="Email address of the user",
        default=None,
        examples=["alice@example.com"],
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
        return None if value is None else check_name(value)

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
        return None if value is None else value.strip().lower()


class UserUpdate(ProfileUpdate):
    """
    Payload for an admin updating any user. All fields are optional.
    """

    password: str | None = Field(
        description=PASSWORD_DESCRIPTION,
        default=None,
        min_length=8,
        max_length=32,
        examples=["NewSecret@456"],
    )
    role: Role | None = Field(description="Role of the user", default=None, examples=["admin"])

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str | None) -> str | None:
        """
        Enforce password complexity rules when a new password is provided.

        Args:
            value (str | None): The raw password value from the request, or None if not provided.

        Returns:
            str | None: The validated password, unchanged, or None.

        Raises:
            ValueError: If the password is provided but does not meet the complexity requirements.
        """
        return None if value is None else check_password(value)


class PasswordChange(BaseModel):
    """
    Payload for a user changing their own password.
    """

    # Any text, of any length, as at login. min_length=0 refuses nothing, but a constraint makes
    # Pydantic check the text: a lone surrogate gets its 422 instead of reaching bcrypt.
    current_password: str = Field(
        description="The user's current password", min_length=0, examples=["Secret@123"]
    )
    new_password: str = Field(
        description=PASSWORD_DESCRIPTION, min_length=8, max_length=32, examples=["NewSecret@456"]
    )

    @field_validator("new_password")
    @classmethod
    def validate_new_password(cls, value: str) -> str:
        """
        Enforce password complexity rules on the new password.

        Args:
            value (str): The new plain-text password.

        Returns:
            str: The validated password, unchanged.

        Raises:
            ValueError: If the password does not meet the complexity requirements.
        """
        return check_password(value)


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
    role: Role = Field(description="Role of the user", examples=["user"])
    is_active: bool = Field(description="Whether the user account is active", examples=[True])
    is_blocked: bool = Field(description="Whether the user account is blocked", examples=[False])
    is_pending: bool = Field(
        description="Whether the user has yet to set a password, with an invite", examples=[False]
    )
    created_at: datetime = Field(
        description="Timestamp when the user was created", examples=["2024-01-01T12:00:00Z"]
    )
    updated_at: datetime = Field(
        description="Timestamp when the user was last updated", examples=["2024-01-02T15:30:00Z"]
    )

    model_config: ClassVar[ConfigDict] = ConfigDict(from_attributes=True)


class ProfileResponse(UserResponse):
    """
    The current user, and what the request's token may do.
    """

    token_scope: TokenScope | None = Field(
        description="Scope of the personal token this request carries; null after a login",
        examples=["read"],
    )


class UserListResponse(BaseModel):
    """
    Paginated list of users.
    """

    total: int = Field(
        description="Number of users that match the filters, in every page", examples=[100]
    )
    limit: int = Field(
        description="Maximum number of users returned in this response", examples=[10]
    )
    offset: int = Field(description="Number of users skipped before this response", examples=[0])
    users: list[UserResponse] = Field(description="List of users in this page of results")


class TokenResponse(BaseModel):
    """
    Tokens issued at login and on refresh.
    """

    access_token: str = Field(description="Short-lived JWT to send as `Authorization: Bearer`")
    refresh_token: str = Field(description="Long-lived token to get a new pair at /auth/refresh")
    token_type: Literal["bearer"] = Field(description="Always `bearer`", default="bearer")
    expires_in: int = Field(description="Lifetime of the access token, in seconds", examples=[900])


class RefreshTokenRequest(BaseModel):
    """
    Payload carrying a refresh token, for /auth/refresh and /auth/logout.
    """

    refresh_token: str = Field(
        description="The refresh token received at login or last refresh",
        max_length=REFRESH_TOKEN_MAX_LENGTH,
    )
