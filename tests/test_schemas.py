"""
Schema Validation Tests

Tests for Pydantic validators defined in UserCreate and UserUpdate.
"""

from __future__ import annotations

from pydantic import ValidationError
from pytest import raises

from dummy_user_manager.schemas.user import UserCreate, UserUpdate


class TestUserCreateNameValidation:
    """
    Tests for the name field validator on UserCreate.
    """
    def test_valid_name(self) -> None:
        """
        A name with first and last name passes validation unchanged.
        """
        user: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="secret123"
        )
        assert user.name == "Alice Silva"

    def test_name_is_stripped(self) -> None:
        """
        Leading and trailing whitespace is stripped from the name.
        """
        user: UserCreate = UserCreate(
            name="  Alice Silva  ", email="alice@example.com", password="secret123"
        )
        assert user.name == "Alice Silva"

    def test_name_with_accents(self) -> None:
        """
        Names with accented characters are accepted.
        """
        user: UserCreate = UserCreate(
            name="João Conceição", email="joao@example.com", password="secret123"
        )
        assert user.name == "João Conceição"

    def test_name_single_word_raises(self) -> None:
        """
        A single-word name raises a validation error.
        """
        with raises(ValidationError, match="first and last name"):
            UserCreate(name="Alice", email="alice@example.com", password="secret123")

    def test_name_with_numbers_raises(self) -> None:
        """
        A name containing digits raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice 123", email="alice@example.com", password="secret123")

    def test_name_with_special_chars_raises(self) -> None:
        """
        A name containing special characters raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice @Silva", email="alice@example.com", password="secret123")


class TestUserCreateEmailValidation:
    """
    Tests for the email field validator on UserCreate.
    """
    def test_email_normalized_to_lowercase(self) -> None:
        """
        Uppercase email input is normalized to lowercase.
        """
        user: UserCreate = UserCreate(
            name="Alice Silva", email="ALICE@EXAMPLE.COM", password="secret123"
        )
        assert user.email == "alice@example.com"

    def test_email_stripped(self) -> None:
        """
        Leading and trailing whitespace is stripped from the email.
        """
        user: UserCreate = UserCreate(
            name="Alice Silva", email="  alice@example.com  ", password="secret123"
        )
        assert user.email == "alice@example.com"

    def test_invalid_email_raises(self) -> None:
        """
        A string without a valid email format raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice Silva", email="not-an-email", password="secret123")

    def test_email_missing_domain_raises(self) -> None:
        """
        An email with a missing domain raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice Silva", email="alice@", password="secret123")


class TestUserUpdateValidation:
    """
    Tests for field validators on UserUpdate.
    """
    def test_all_fields_optional(self) -> None:
        """
        An empty UserUpdate is valid with all fields defaulting to None.
        """
        update: UserUpdate = UserUpdate()
        assert update.name is None
        assert update.email is None
        assert update.password is None

    def test_partial_update_name(self) -> None:
        """
        A UserUpdate with only name provided is valid.
        """
        update: UserUpdate = UserUpdate(name="Bob Ferreira")
        assert update.name == "Bob Ferreira"

    def test_update_name_single_word_raises(self) -> None:
        """
        A single-word name in UserUpdate raises a validation error.
        """
        with raises(ValidationError, match="first and last name"):
            UserUpdate(name="Bob")

    def test_update_email_normalized(self) -> None:
        """
        Uppercase email in UserUpdate is normalized to lowercase.
        """
        update: UserUpdate = UserUpdate(email="BOB@EXAMPLE.COM")
        assert update.email == "bob@example.com"
