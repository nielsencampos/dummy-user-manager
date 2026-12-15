"""
Property-Based Tests

Hypothesis tests for the schema validators (names, email normalization, passwords and the 72-byte
bcrypt cap) and for `_to_response()`, which must never expose a password. The example counts
come from the profile loaded in conftest.py (`dev` locally, `ci` in CI).
"""

from __future__ import annotations

from datetime import UTC, datetime
from json import loads
from string import ascii_letters, ascii_lowercase, ascii_uppercase, digits
from typing import Any, Final
from uuid import UUID

from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel, ValidationError
from pytest import mark, raises

from dummy_user_manager.schemas import (
    PasswordChange,
    ProfileUpdate,
    Role,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from dummy_user_manager.services.user_service import _to_response

VALID_PASSWORD: Final[str] = "Valid@123"
VALID_EMAIL: Final[str] = "someone@example.com"
VALID_NAME: Final[str] = "Ana Souza"

# The letters NAME_PATTERN means to accept: ASCII and Latin-1 letters (accents). U+00D7 (×) and
# U+00F7 (÷) sit inside its À-ÿ range but are not letters; they have their own (xfail) test.
LATIN1_LETTERS: Final[str] = "".join(
    chr(code) for code in range(0xC0, 0x100) if chr(code) not in "×÷"
)
NAME_LETTERS: Final[str] = ascii_letters + LATIN1_LETTERS
# Characters that are not letters at all, so a name holding one is refused.
NOT_LETTERS: Final[str] = digits + "!@#$%&*()_-+=.,;:'\"?/\\|<>[]{}~`^"

# Password character classes as PASSWORD_PATTERN reads them: [A-Z], [a-z], \d and [^A-Za-z0-9].
# Specials are 1-byte ASCII symbols, plus WIDE ones: 2-byte (é, ç), 3-byte (€, ✓) and 4-byte
# (emoji) UTF-8 characters, which reach the 72-byte cap well before 32 characters.
WIDE: Final[str] = "éçãü€✓😀🔒"
SPECIALS: Final[str] = "!@#$%^&*()-_=+[]{};:,.<>/?~ " + WIDE


def names(min_words: int = 2, max_words: int = 4) -> st.SearchStrategy[list[str]]:
    """
    Words of letters only, accents included, as a name is made of.

    Args:
        min_words (int): The fewest words.
        max_words (int): The most words.

    Returns:
        st.SearchStrategy[list[str]]: The words.
    """
    word: st.SearchStrategy[str] = st.text(alphabet=NAME_LETTERS, min_size=1, max_size=12)

    return st.lists(word, min_size=min_words, max_size=max_words)


def payload_error_fields(model: type[BaseModel], **values: Any) -> set[str]:
    """
    Validate values against a model and return the fields that failed.

    Args:
        model (type[BaseModel]): The schema.
        **values (Any): The payload.

    Returns:
        set[str]: The names of the invalid fields; empty when the payload is valid.
    """
    try:
        model(**values)
    except ValidationError as exception:
        return {str(error["loc"][0]) for error in exception.errors()}

    return set()


class TestNameProperties:
    """
    Properties of the name validator, shared by UserCreate, ProfileUpdate and UserUpdate.
    """

    @given(words=names(), padding=st.text(alphabet=" \t\n", max_size=3))
    def test_letters_in_two_or_more_words_are_accepted(
        self, words: list[str], padding: str
    ) -> None:
        """
        Two or more words of letters, accents included, are accepted, and only the surrounding
        whitespace is removed.

        Args:
            words (list[str]): The words of the name.
            padding (str): Whitespace around it.
        """
        name: str = " ".join(words)

        assert (
            UserCreate(
                name=padding + name + padding, email=VALID_EMAIL, password=VALID_PASSWORD
            ).name
            == name
        )
        assert ProfileUpdate(name=name).name == name
        assert UserUpdate(name=name).name == name

    @given(word=st.text(alphabet=NAME_LETTERS, min_size=1, max_size=40))
    def test_one_word_is_refused(self, word: str) -> None:
        """
        A single word is never enough: the last name is required.

        Args:
            word (str): The only word.
        """
        assert "name" in payload_error_fields(ProfileUpdate, name=word)

    @given(words=names(), position=st.integers(min_value=0), bad=st.sampled_from(NOT_LETTERS))
    def test_a_non_letter_is_refused(self, words: list[str], position: int, bad: str) -> None:
        """
        A digit or a symbol anywhere in the name makes it invalid.

        Args:
            words (list[str]): The words of the name.
            position (int): Where to put the bad character (modulo the length).
            bad (str): The character.
        """
        name: str = " ".join(words)
        index: int = position % (len(name) + 1)

        assert "name" in payload_error_fields(ProfileUpdate, name=name[:index] + bad + name[index:])

    @mark.xfail(
        strict=True,
        reason="Known bug, reported: NAME_PATTERN's À-ÿ range includes × (U+00D7) and ÷ "
        "(U+00F7), which are not letters.",
    )
    @given(words=names(), sign=st.sampled_from("×÷"))
    def test_multiplication_and_division_signs_are_refused(
        self, words: list[str], sign: str
    ) -> None:
        """
        × and ÷ are symbols, not letters, so a name holding one is refused.

        Args:
            words (list[str]): The words of the name.
            sign (str): The symbol.
        """
        assert "name" in payload_error_fields(ProfileUpdate, name=" ".join(words) + sign)


def emails() -> st.SearchStrategy[str]:
    """
    Plain ASCII addresses in mixed case, the kind email-validator accepts as they are.

    Returns:
        st.SearchStrategy[str]: The addresses.
    """
    atom: st.SearchStrategy[str] = st.text(
        alphabet=ascii_letters + digits + "_+-", min_size=1, max_size=10
    )
    label: st.SearchStrategy[str] = st.text(alphabet=ascii_letters, min_size=1, max_size=10)
    local: st.SearchStrategy[str] = st.lists(atom, min_size=1, max_size=3).map(".".join)
    domain: st.SearchStrategy[str] = st.lists(label, min_size=1, max_size=2).map(".".join)
    tld: st.SearchStrategy[str] = st.text(alphabet=ascii_letters, min_size=2, max_size=6)

    return st.builds(lambda a, b, c: f"{a}@{b}.{c}", local, domain, tld)


class TestEmailProperties:
    """
    Properties of the email normalization.
    """

    @given(email=emails(), padding=st.text(alphabet=" ", max_size=2))
    def test_normalized_to_lowercase(self, email: str, padding: str) -> None:
        """
        Every model stores the address lowercased and stripped.

        Args:
            email (str): The address.
            padding (str): Spaces around it.
        """
        created: str = UserCreate(
            name=VALID_NAME, email=padding + email + padding, password=VALID_PASSWORD
        ).email

        assert created == email.lower()
        assert ProfileUpdate(email=email).email == email.lower()
        assert UserUpdate(email=email).email == email.lower()

    @given(email=emails())
    def test_normalization_is_idempotent(self, email: str) -> None:
        """
        Normalizing an already normalized address changes nothing.

        Args:
            email (str): The address.
        """
        once: str | None = ProfileUpdate(email=email).email

        assert ProfileUpdate(email=once).email == once

    @given(email=emails(), flips=st.lists(st.booleans(), min_size=40, max_size=40))
    def test_case_variants_are_the_same_address(self, email: str, flips: list[bool]) -> None:
        """
        Two spellings that differ only in case normalize to the same address, so the unique
        index and the login see one user.

        Args:
            email (str): The address.
            flips (list[bool]): Which characters to swap the case of.
        """
        variant: str = "".join(
            char.swapcase() if flip else char for char, flip in zip(email, flips * 4, strict=False)
        )

        assert ProfileUpdate(email=variant).email == ProfileUpdate(email=email).email


@st.composite
def passwords(
    draw: st.DrawFn,
    min_size: int = 8,
    max_size: int = 32,
    without: str = "",
) -> str:
    """
    Passwords with every required class (unless left out), padded to a length in range with
    characters of any class, in a random order. How many of the padding characters are WIDE is
    drawn on its own, so passwords both under and over 72 bytes come up often.

    Args:
        draw (st.DrawFn): Hypothesis's draw function.
        min_size (int): The fewest characters.
        max_size (int): The most characters.
        without (str): The class to leave out: "upper", "lower", "digit" or "special".

    Returns:
        str: The password.
    """
    classes: dict[str, str] = {
        "upper": ascii_uppercase,
        "lower": ascii_lowercase,
        "digit": digits,
        "special": SPECIALS,
    }
    kept: dict[str, str] = {name: chars for name, chars in classes.items() if name != without}
    required: list[str] = [draw(st.sampled_from(chars)) for chars in kept.values()]
    size: int = draw(st.integers(min_value=max(min_size, len(required)), max_value=max_size))
    room: int = size - len(required)
    # Half the time as many WIDE characters as fit, or Hypothesis's bias to small numbers would
    # rarely cross 72 bytes.
    wide: int = (
        draw(st.integers(min_value=0, max_value=room) | st.just(room)) if "special" in kept else 0
    )
    filler: list[str] = draw(st.lists(st.sampled_from(WIDE), min_size=wide, max_size=wide)) + draw(
        st.lists(
            st.sampled_from("".join(kept.values())),
            min_size=room - wide,
            max_size=room - wide,
        )
    )

    return "".join(draw(st.permutations(required + filler)))


class TestPasswordProperties:
    """
    Properties of the password rules, the same for UserCreate, UserUpdate and PasswordChange.
    """

    @staticmethod
    def accepted(password: str) -> list[bool]:
        """
        Whether each model that sets a password accepts this one.

        Args:
            password (str): The password.

        Returns:
            list[bool]: UserCreate, UserUpdate and PasswordChange, in that order.
        """
        return [
            not payload_error_fields(
                UserCreate, name=VALID_NAME, email=VALID_EMAIL, password=password
            ),
            not payload_error_fields(UserUpdate, password=password),
            not payload_error_fields(PasswordChange, current_password="x", new_password=password),
        ]

    @given(password=passwords())
    def test_accepted_exactly_when_it_fits_72_bytes(self, password: str) -> None:
        """
        8-32 characters with every class is accepted when it fits bcrypt's 72 bytes in UTF-8 and
        refused when it does not, by all three models alike.

        Args:
            password (str): The password.
        """
        fits: bool = len(password.encode()) <= 72

        assert self.accepted(password) == [fits, fits, fits]

    @given(password=passwords(min_size=4, max_size=7))
    def test_too_short(self, password: str) -> None:
        """
        Fewer than 8 characters is refused, whatever it contains.

        Args:
            password (str): The password.
        """
        assert self.accepted(password) == [False, False, False]

    @given(password=passwords(min_size=33, max_size=60))
    def test_too_long(self, password: str) -> None:
        """
        More than 32 characters is refused, whatever it contains.

        Args:
            password (str): The password.
        """
        assert self.accepted(password) == [False, False, False]

    @mark.parametrize("missing", ["upper", "lower", "digit", "special"])
    @given(data=st.data())
    def test_each_class_is_required(self, missing: str, data: st.DataObject) -> None:
        """
        Leaving out any one class is refused, whatever the length.

        Args:
            missing (str): The class left out.
            data (st.DataObject): Hypothesis's interactive draw.
        """
        password: str = data.draw(passwords(without=missing))

        assert self.accepted(password) == [False, False, False]


ROLES: Final[list[str]] = [role.value for role in Role]
RESPONSE_FIELDS: Final[set[str]] = set(UserResponse.model_fields)


@st.composite
def user_rows(draw: st.DrawFn) -> dict[str, Any]:
    """
    Rows as the repository returns them: every column, password hash included, sometimes with
    extra keys.

    Args:
        draw (st.DrawFn): Hypothesis's draw function.

    Returns:
        dict[str, Any]: The row.
    """
    moments: st.SearchStrategy[datetime] = st.datetimes(
        min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1), timezones=st.just(UTC)
    )
    row: dict[str, Any] = {
        "id": str(draw(st.uuids())),
        "name": " ".join(draw(names())),
        "email": draw(emails()).lower(),
        "password": "$2b$12$"
        + draw(st.text(alphabet=ascii_letters + digits + "./", min_size=53, max_size=53)),
        "role": draw(st.sampled_from(ROLES)),
        "is_active": draw(st.booleans()),
        "is_blocked": draw(st.booleans()),
        "failed_login_attempts": draw(st.integers(min_value=0, max_value=10)),
        "created_at": draw(moments),
        "updated_at": draw(moments),
    }
    extra: dict[str, Any] = draw(
        st.dictionaries(st.sampled_from(["token_hash", "plain_password", "secret"]), st.text())
    )

    return row | extra


class TestToResponseProperties:
    """
    Properties of `_to_response()`, the one place repository rows become API responses.
    """

    @given(row=user_rows())
    def test_never_exposes_the_password(self, row: dict[str, Any]) -> None:
        """
        The response and its JSON have exactly the public fields: never the hash, the counter
        or any extra key of the row.

        Args:
            row (dict[str, Any]): The repository row.
        """
        response: UserResponse = _to_response(row)
        body: str = response.model_dump_json()

        assert set(response.model_dump()) == RESPONSE_FIELDS
        assert set(loads(body)) == RESPONSE_FIELDS
        assert row["password"] not in body

    @given(row=user_rows())
    def test_round_trip(self, row: dict[str, Any]) -> None:
        """
        Every public field comes back unchanged, and the JSON parses back into the same response.

        Args:
            row (dict[str, Any]): The repository row.
        """
        response: UserResponse = _to_response(row)

        assert {field: getattr(response, field) for field in RESPONSE_FIELDS} == {
            field: row[field] for field in RESPONSE_FIELDS
        }
        assert UUID(response.id) == UUID(row["id"])
        assert UserResponse.model_validate_json(response.model_dump_json()) == response

    def test_missing_column_fails_loudly(self) -> None:
        """
        A row without a public column is a programming error, not a silently empty field.
        """
        with raises(KeyError):
            _to_response({"id": "x"})
