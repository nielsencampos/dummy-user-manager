"""
Schema Validation Tests

Tests for Pydantic validators defined in UserCreate and UserUpdate.
"""

from __future__ import annotations

from pydantic import ValidationError
from pytest import raises

from dummy_user_manager.schemas import PasswordChange, UserCreate, UserUpdate


class TestUserCreateNameValidation:
    """
    Tests for the name field validator on UserCreate.
    """

    def test_valid_name(self) -> None:
        """
        A name with first and last name passes validation unchanged.
        """
        user: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="Secret@123"
        )

        assert user.name == "Alice Silva"

    def test_name_is_stripped(self) -> None:
        """
        Leading and trailing whitespace is stripped from the name.
        """
        user: UserCreate = UserCreate(
            name="  Alice Silva  ", email="alice@example.com", password="Secret@123"
        )

        assert user.name == "Alice Silva"

    def test_name_with_accents(self) -> None:
        """
        Names with accented characters are accepted.
        """
        user: UserCreate = UserCreate(
            name="João Conceição", email="joao@example.com", password="Secret@123"
        )

        assert user.name == "João Conceição"

    def test_name_single_word_raises(self) -> None:
        """
        A single-word name raises a validation error.
        """
        with raises(ValidationError, match="first and last name"):
            UserCreate(name="Alice", email="alice@example.com", password="Secret@123")

    def test_name_with_numbers_raises(self) -> None:
        """
        A name containing digits raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice 123", email="alice@example.com", password="Secret@123")

    def test_name_with_special_chars_raises(self) -> None:
        """
        A name containing special characters raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice @Silva", email="alice@example.com", password="Secret@123")


class TestUserCreateEmailValidation:
    """
    Tests for the email field validator on UserCreate.
    """

    def test_email_normalized_to_lowercase(self) -> None:
        """
        Uppercase email input is normalized to lowercase.
        """
        user: UserCreate = UserCreate(
            name="Alice Silva", email="ALICE@EXAMPLE.COM", password="Secret@123"
        )

        assert user.email == "alice@example.com"

    def test_email_stripped(self) -> None:
        """
        Leading and trailing whitespace is stripped from the email.
        """
        user: UserCreate = UserCreate(
            name="Alice Silva", email="  alice@example.com  ", password="Secret@123"
        )

        assert user.email == "alice@example.com"

    def test_invalid_email_raises(self) -> None:
        """
        A string without a valid email format raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice Silva", email="not-an-email", password="Secret@123")

    def test_email_missing_domain_raises(self) -> None:
        """
        An email with a missing domain raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice Silva", email="alice@", password="Secret@123")


class TestUserCreatePasswordValidation:
    """
    Tests for the password field validator on UserCreate.
    """

    def test_valid_password(self) -> None:
        """
        A password meeting all complexity rules passes validation unchanged.
        """
        user: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="Secret@123"
        )

        assert user.password == "Secret@123"

    def test_password_too_short_raises(self) -> None:
        """
        A password shorter than 8 characters raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(name="Alice Silva", email="alice@example.com", password="Ab@1234")

    def test_password_too_long_raises(self) -> None:
        """
        A password longer than 32 characters raises a validation error.
        """
        with raises(ValidationError):
            UserCreate(
                name="Alice Silva",
                email="alice@example.com",
                password="Secret@1" + "x" * 25,
            )

    def test_password_missing_uppercase_raises(self) -> None:
        """
        A password without an uppercase letter raises a validation error.
        """
        with raises(ValidationError, match="uppercase"):
            UserCreate(name="Alice Silva", email="alice@example.com", password="secret@123")

    def test_password_missing_lowercase_raises(self) -> None:
        """
        A password without a lowercase letter raises a validation error.
        """
        with raises(ValidationError, match="lowercase"):
            UserCreate(name="Alice Silva", email="alice@example.com", password="SECRET@123")

    def test_password_missing_digit_raises(self) -> None:
        """
        A password without a digit raises a validation error.
        """
        with raises(ValidationError, match="digit"):
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@abc")

    def test_password_missing_special_char_raises(self) -> None:
        """
        A password without a special character raises a validation error.
        """
        with raises(ValidationError, match="special"):
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret1234")

    def test_password_ending_in_a_line_break_raises(self) -> None:
        """
        A line break at the end is refused like one anywhere else, though the rest is valid.
        """
        with raises(ValidationError, match="Password must be"):
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123\n")

    def test_password_over_72_bytes_raises(self) -> None:
        """
        A 32-character password that takes more than 72 bytes in UTF-8 raises a validation error,
        since bcrypt cannot hash it.
        """
        with raises(ValidationError, match="72 bytes"):
            UserCreate(
                name="Alice Silva", email="alice@example.com", password="Aa1!" + "\U0001f600" * 28
            )

    def test_accented_password_within_72_bytes(self) -> None:
        """
        Accented letters take 2 bytes each, and a 32-character password with them still fits.
        """
        password: str = "Aa1!" + "ç" * 28
        user: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password=password
        )

        assert user.password == password

    def test_new_password_over_72_bytes_raises(self) -> None:
        """
        The byte limit also applies to the new password of a password change.
        """
        with raises(ValidationError, match="72 bytes"):
            PasswordChange(current_password="Secret@123", new_password="Aa1!" + "\U0001f600" * 28)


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
