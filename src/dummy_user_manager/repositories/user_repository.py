"""
User Repository

Data access layer responsible for all direct interactions with the users table.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any, Final, LiteralString
from uuid import UUID, uuid4

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    UserEmailNotFoundError,
    UserNotFoundError,
)
from dummy_user_manager.db import Database

USER_COLUMNS: Final[LiteralString] = (
    "id, name, email, password, role, is_active, is_blocked, "
    "is_pending, failed_login_attempts, created_at, updated_at"
)

# The columns update() may set, each with its SQL: no other text reaches the statement.
UPDATABLE_COLUMNS: Final[dict[str, LiteralString]] = {
    "name": "name = %s",
    "email": "email = %s",
    "password": "password = %s",
    "role": "role = %s",
    "is_pending": "is_pending = %s",
}
EMAIL_INDEX: Final[str] = "users_email_key"
# The same in every engine: the start of the transaction in PostgreSQL, of the statement in MySQL.
TOUCH: Final[LiteralString] = "updated_at = CURRENT_TIMESTAMP(6)"
NUL: Final[str] = "\x00"


def parse_uuid(value: str) -> UUID | None:
    """
    Parse an ID. A string that is not a UUID cannot match a row, and the database would refuse it
    as a parameter instead of finding nothing.

    Queries take the parsed UUID, never the string: Python accepts spellings that no database does,
    such as `urn:uuid:...`, and each engine stores an ID its own way.

    Args:
        value (str): The candidate ID.

    Returns:
        UUID | None: The UUID, or None when the string is not one.
    """
    try:
        return UUID(value)
    except ValueError:
        return None


def _lower(value: str) -> str:
    """
    Put a filter in lowercase, one letter at a time.

    The database does not do it because each engine knows its own letters, and the same filter would
    find different users. And not `str.lower()` on the whole text, which writes a capital sigma in
    two ways, by its place in the word, and a Turkish dotted I as two characters.

    Args:
        value (str): The text.

    Returns:
        str: The text in lowercase, with the same length.
    """
    return "".join(letter.lower()[0] for letter in value)


def _contains(value: str) -> str:
    """
    Build the LIKE pattern for "contains this text", with the text's own `%`, `_` and `\\`
    escaped, so they match themselves.

    Args:
        value (str): The text to look for.

    Returns:
        str: The pattern.
    """
    escaped: str = value.replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_")

    return f"%{escaped}%"


class UserRepository:
    """
    Data access layer for the users table.
    """

    def __init__(self, database: Database) -> None:
        """
        Initialize UserRepository with the database it borrows connections from.

        Args:
            database (Database): Lends a connection per unit of work.
        """
        self.database: Database = database

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """
        Run the block in one transaction (a savepoint when one is already open): committed when
        the block ends, rolled back when it raises. Row locks taken inside last until then.

        Every repository on the same Database takes part in it.

        Yields:
            None: Control, inside the transaction.
        """
        with self.database.transaction():
            yield

    def run[Result](self, work: Callable[[], Result]) -> Result:
        """
        Run a whole unit of work in one transaction, again if a deadlock ends it: see
        `Database.run()`. Every repository on the same Database takes part in it.

        Args:
            work (Callable[[], Result]): The unit of work.

        Returns:
            Result: What the work returned.
        """
        return self.database.run(work)

    def _fetch_by_id(self, query: LiteralString, user_id: str) -> dict[str, Any]:
        """
        Run a query about one user, whose only parameter is the user's ID.

        Args:
            query (LiteralString): The SQL, with one `%s` placeholder.
            user_id (str): The UUID of the user.

        Returns:
            dict[str, Any]: The row.

        Raises:
            UserNotFoundError: If the ID is not a UUID or no user has it.
        """
        parsed: UUID | None = parse_uuid(user_id)
        row: dict[str, Any] | None = (
            None if parsed is None else self.database.fetch_one(query, [parsed])
        )

        if row is None:
            raise UserNotFoundError(user_id)

        return row

    def get_all(
        self,
        limit: int = 20,
        offset: int = 0,
        name: str | None = None,
        email: str | None = None,
        is_active: bool | None = None,
    ) -> tuple[list[dict[str, Any]], int]:
        """
        Return a paginated and optionally filtered list of users alongside the total count.

        Args:
            limit (int): Maximum number of records to return.
            offset (int): Number of records to skip before returning results.
            name (str | None): Optional partial name filter (case-insensitive).
            email (str | None): Optional partial email filter (case-insensitive).
            is_active (bool | None): Optional filter by active status.

        Returns:
            tuple[list[dict[str, Any]], int]: A list of user dicts and the total matching count.
        """
        # No name or email holds a NUL character, and PostgreSQL refuses one as a parameter.
        if NUL in (name or "") or NUL in (email or ""):
            return [], 0

        conditions: list[LiteralString] = []
        parameters: list[Any] = []
        texts: list[tuple[LiteralString, str | None]] = [("name", name), ("email", email)]

        for column, text in texts:
            if text is None:
                continue

            condition, values = self.database.engine.contains(
                column, _contains(text), _contains(_lower(text))
            )

            conditions.append(condition)
            parameters.extend(values)

        if is_active is not None:
            conditions.append("is_active = %s")
            parameters.append(is_active)

        where: LiteralString = "WHERE " + " AND ".join(conditions) if conditions else ""

        with self.database.connection():
            total_row: dict[str, Any] | None = self.database.fetch_one(
                f"SELECT COUNT(1) AS quantity FROM users {where}", parameters
            )
            rows: list[dict[str, Any]] = self.database.fetch_all(
                f"SELECT {USER_COLUMNS} FROM users {where} "
                "ORDER BY created_at ASC, id ASC LIMIT %s OFFSET %s",
                [*parameters, limit, offset],
            )

        total: int = total_row["quantity"] if total_row is not None else 0

        return rows, total

    def get_by_id(self, user_id: str) -> dict[str, Any]:
        """
        Return a single user by ID.

        Args:
            user_id (str): The UUID of the user to retrieve.

        Returns:
            dict[str, Any]: The user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        return self._fetch_by_id(f"SELECT {USER_COLUMNS} FROM users WHERE id = %s", user_id)

    def lock(self, user_id: str) -> dict[str, Any]:
        """
        Lock a user's row until the transaction ends, and return it as it is now: whoever held the
        lock has committed, and nobody changes the row until this transaction does.

        Call it inside `transaction()`. A caller that also needs `lock_active_admins()` takes that
        one first, so two requests never wait for each other.

        Args:
            user_id (str): The UUID of the user to lock.

        Returns:
            dict[str, Any]: The user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        return self._fetch_by_id(
            f"SELECT {USER_COLUMNS} FROM users WHERE id = %s {self.database.engine.lock_row}",
            user_id,
        )

    def create(
        self,
        name: str,
        email: str,
        hashed_password: str,
        role: str = "user",
        is_pending: bool = False,
    ) -> dict[str, Any]:
        """
        Insert a new user and return the created record.

        The unique index on lower(email) is the check, so two requests creating the same email at
        once cannot both succeed.

        Args:
            name (str): Full name of the user.
            email (str): Email address of the user (must be unique).
            hashed_password (str): Pre-hashed password string.
            role (str): The user's role, `admin` or `user`.
            is_pending (bool): Whether the user has yet to set a password: the hash is then of a
                secret nobody knows.

        Returns:
            dict[str, Any]: The newly created user record.

        Raises:
            EmailAlreadyExistsError: If the email is already registered.
        """
        user_id: UUID = uuid4()

        def insert() -> dict[str, Any]:
            """
            Insert the user and read it back, with the values the database gave it.

            Returns:
                dict[str, Any]: The newly created user record.
            """
            self.database.execute(
                "INSERT INTO users (id, name, email, password, role, is_pending) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                [user_id, name, email, hashed_password, role, is_pending],
            )

            return self.get_by_id(str(user_id))

        return self._write_email(insert, email)

    def _write_email(self, work: Callable[[], dict[str, Any]], email: str) -> dict[str, Any]:
        """
        Run a write that may break the unique email. Inside a transaction it runs in a savepoint, so
        the error does not abort the rest.

        Args:
            work (Callable[[], dict[str, Any]]): The write, which returns the user.
            email (str): The email it writes, for the error.

        Returns:
            dict[str, Any]: The user record.

        Raises:
            EmailAlreadyExistsError: If another user has the email.
        """
        try:
            return self.database.run(work)
        except Exception as exception:
            if self.database.engine.violates(exception, EMAIL_INDEX):
                raise EmailAlreadyExistsError(email) from exception

            raise

    def update(self, user_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """
        Apply partial field updates to a user.

        Args:
            user_id (str): The UUID of the user to update.
            fields (dict[str, Any]):
                Column names (name, email, password, role or is_pending) to new values. An empty
                dict returns the user unchanged; any other column is ignored.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            EmailAlreadyExistsError: If the new email is already in use by another user.
        """
        current: dict[str, Any] = self.get_by_id(user_id)
        allowed: dict[str, Any] = {
            key: value for key, value in fields.items() if key in UPDATABLE_COLUMNS
        }

        if not allowed:
            return current

        assignments: LiteralString = ", ".join(
            [*(UPDATABLE_COLUMNS[key] for key in allowed), TOUCH]
        )

        return self._write_email(
            lambda: self._update_row(current["id"], assignments, [*allowed.values()]),
            allowed.get("email", ""),
        )

    def _update_row(
        self, user_id: str, assignments: LiteralString, values: Sequence[Any] = ()
    ) -> dict[str, Any]:
        """
        Run an UPDATE of one user and return the updated record.

        Args:
            user_id (str): The UUID of the user.
            assignments (LiteralString): The SET list, fixed SQL from this class.
            values (Sequence[Any]): The values for its placeholders.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        parsed: UUID | None = parse_uuid(user_id)

        def update() -> dict[str, Any]:
            """
            Update the row, which locks it, and read it back.

            Returns:
                dict[str, Any]: The updated user record.
            """
            self.database.execute(
                f"UPDATE users SET {assignments} WHERE id = %s", [*values, parsed]
            )

            return self.get_by_id(user_id)

        if parsed is None:
            raise UserNotFoundError(user_id)

        return self.database.run(update)

    def _set_state(self, user_id: str, assignments: LiteralString) -> dict[str, Any]:
        """
        Run an UPDATE of the state columns on one user and return the updated record.

        Args:
            user_id (str): The UUID of the user.
            assignments (LiteralString): The SET list, fixed SQL from this class.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        return self._update_row(user_id, f"{assignments}, {TOUCH}")

    def inactivate(self, user_id: str) -> dict[str, Any]:
        """
        Set is_active to False for the given user.

        Args:
            user_id (str): The UUID of the user to inactivate.

        Returns:
            dict[str, Any]: The updated user record with is_active set to False.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        return self._set_state(user_id, "is_active = FALSE")

    def reactivate(self, user_id: str) -> dict[str, Any]:
        """
        Set is_active to True, is_blocked to False, and reset failed_login_attempts to 0.

        Args:
            user_id (str): The UUID of the user to reactivate.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        return self._set_state(
            user_id, "is_active = TRUE, is_blocked = FALSE, failed_login_attempts = 0"
        )

    def unblock(self, user_id: str) -> dict[str, Any]:
        """
        Set is_active to True, is_blocked to False,
        and reset failed_login_attempts for the given user.

        Args:
            user_id (str): The UUID of the user to unblock.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        return self.reactivate(user_id)

    def get_by_email(self, email: str) -> dict[str, Any]:
        """
        Return a single user by email address, case-insensitively (through the unique index).

        Args:
            email (str): The email address to look up.

        Returns:
            dict[str, Any]: The user record.

        Raises:
            UserEmailNotFoundError: If no user with the given email exists.
        """
        row: dict[str, Any] | None = None

        # No email holds a NUL character, and PostgreSQL refuses one as a parameter.
        if NUL not in email:
            row = self.database.fetch_one(
                f"SELECT {USER_COLUMNS} FROM users WHERE lower(email) = lower(%s)", [email]
            )

        if row is None:
            raise UserEmailNotFoundError(email)

        return row

    def count_admins(self) -> int:
        """
        Return how many admins exist, active or not. One who has yet to set a password does not
        count: nobody can log in as them.

        Returns:
            int: The number of admins.
        """
        row: dict[str, Any] | None = self.database.fetch_one(
            "SELECT COUNT(1) AS quantity FROM users WHERE role = 'admin' AND NOT is_pending"
        )

        return row["quantity"] if row is not None else 0

    def lock_active_admins(self) -> set[str]:
        """
        Lock the rows of every usable admin (active, not blocked and with a password set) until the
        transaction ends, and return their IDs.

        Two requests that each remove or block a different admin take these locks in the same
        order, so the second waits for the first and then sees what is left, instead of both
        seeing two admins and leaving none. Call it inside `transaction()`, before any other lock.

        Returns:
            set[str]: The UUIDs of the usable admins.
        """
        # MySQL locks every row it reads, the ones it then leaves out too. The hint makes it read
        # only the admins, so this does not wait for a plain user's login. PostgreSQL sees a
        # comment.
        rows: list[dict[str, Any]] = self.database.fetch_all(
            "SELECT /*+ INDEX(users users_role_idx) */ id FROM users WHERE role = 'admin' "
            "AND is_active AND NOT is_blocked AND NOT is_pending ORDER BY id FOR UPDATE"
        )

        return {row["id"] for row in rows}

    def increment_failed_attempts(self, user_id: str) -> int:
        """
        Increment failed_login_attempts by 1 and return the new value. The UPDATE locks the row
        until the value is read, so two wrong passwords at the same moment both count, and each
        gets its own value.

        Args:
            user_id (str): The UUID of the user whose counter should be incremented.

        Returns:
            int: The updated failed_login_attempts count.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        row: dict[str, Any] = self._update_row(
            user_id, "failed_login_attempts = failed_login_attempts + 1"
        )

        return row["failed_login_attempts"]

    def block(self, user_id: str) -> None:
        """
        Set is_blocked to True for the given user.

        Args:
            user_id (str): The UUID of the user to block.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self._set_state(user_id, "is_blocked = TRUE")

    def reset_failed_attempts(self, user_id: str) -> None:
        """
        Reset failed_login_attempts to 0 for the given user.

        Args:
            user_id (str): The UUID of the user whose counter should be reset.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self._set_state(user_id, "failed_login_attempts = 0")

    def delete(self, user_id: str) -> None:
        """
        Delete the user record; the foreign key deletes their tokens and invite with it.

        Args:
            user_id (str): The UUID of the user to delete.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        parsed: UUID | None = parse_uuid(user_id)

        if (
            parsed is None
            or self.database.execute("DELETE FROM users WHERE id = %s", [parsed]) == 0
        ):
            raise UserNotFoundError(user_id)
