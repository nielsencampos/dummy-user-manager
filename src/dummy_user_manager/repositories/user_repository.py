"""
User Repository

Data access layer responsible for all direct interactions with the users table.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Final, LiteralString
from uuid import UUID

from psycopg import Cursor, sql
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    UserEmailNotFoundError,
    UserNotFoundError,
)
from dummy_user_manager.db import Database

# id is a UUID column; it leaves the repository as text, the form the rest of the app uses.
USER_COLUMNS: Final[LiteralString] = (
    "id::text AS id, name, email, password, role, is_active, is_blocked, "
    "is_pending, failed_login_attempts, created_at, updated_at"
)

# The columns update() may set. They come from the service, never from the request, and are
# checked here too, since they are spliced into the SQL as identifiers.
UPDATABLE_COLUMNS: Final[frozenset[str]] = frozenset(
    {"name", "email", "password", "role", "is_pending"}
)
NUL: Final[str] = "\x00"


def parse_uuid(value: str) -> UUID | None:
    """
    Parse an ID. A string that is not a UUID cannot match a row, and PostgreSQL would refuse
    it as a uuid parameter instead of finding nothing.

    Queries take the parsed UUID, never the string: Python accepts spellings that PostgreSQL does
    not, such as `urn:uuid:...`.

    Args:
        value (str): The candidate ID.

    Returns:
        UUID | None: The UUID, or None when the string is not one.
    """
    try:
        return UUID(value)
    except ValueError:
        return None


def _contains(value: str) -> str:
    """
    Build the ILIKE pattern for "contains this text", with the text's own `%`, `_` and `\\`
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

    @contextmanager
    def _cursor(self) -> Iterator[Cursor[dict[str, Any]]]:
        """
        Borrow a connection for the block, with a cursor whose rows are dicts keyed by column name.

        Yields:
            Cursor[dict[str, Any]]: A new cursor on the borrowed connection.
        """
        with (
            self.database.connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            yield cursor

    def _fetch_user(self, query: LiteralString, parameters: list[Any]) -> dict[str, Any] | None:
        """
        Run a query that returns at most one user row.

        Args:
            query (LiteralString): The SQL, with `%s` placeholders.
            parameters (list[Any]): The values for the placeholders.

        Returns:
            dict[str, Any] | None: The user, or None when no row matched.
        """
        with self._cursor() as cursor:
            return cursor.execute(query, parameters).fetchone()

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
        row: dict[str, Any] | None = None if parsed is None else self._fetch_user(query, [parsed])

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
        # A PostgreSQL text never holds a NUL character, and refuses one as a parameter.
        if NUL in (name or "") or NUL in (email or ""):
            return [], 0

        conditions: list[sql.Composable] = []
        parameters: list[Any] = []

        if name is not None:
            conditions.append(sql.SQL("name ILIKE %s"))
            parameters.append(_contains(name))
        if email is not None:
            conditions.append(sql.SQL("email ILIKE %s"))
            parameters.append(_contains(email))
        if is_active is not None:
            conditions.append(sql.SQL("is_active = %s"))
            parameters.append(is_active)

        where_clause: sql.Composable = (
            sql.SQL("WHERE ") + sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("")
        )

        with self._cursor() as cursor:
            total_row: dict[str, Any] | None = cursor.execute(
                sql.SQL("SELECT COUNT(1) AS quantity FROM users {}").format(where_clause),
                parameters,
            ).fetchone()
            rows: list[dict[str, Any]] = cursor.execute(
                sql.SQL(
                    f"SELECT {USER_COLUMNS} FROM users {{}} "
                    "ORDER BY created_at ASC, id ASC LIMIT %s OFFSET %s"
                ).format(where_clause),
                [*parameters, limit, offset],
            ).fetchall()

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
            f"SELECT {USER_COLUMNS} FROM users WHERE id = %s FOR NO KEY UPDATE", user_id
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
        try:
            # A savepoint when the caller is inside a transaction, so the violation does not
            # abort it.
            with self.database.transaction():
                row: dict[str, Any] | None = self._fetch_user(
                    "INSERT INTO users (name, email, password, role, is_pending) "
                    f"VALUES (%s, %s, %s, %s, %s) RETURNING {USER_COLUMNS}",
                    [name, email, hashed_password, role, is_pending],
                )
        except UniqueViolation as exception:
            raise EmailAlreadyExistsError(email) from exception

        if row is None:
            raise RuntimeError(f"INSERT ... RETURNING gave no row (email={email})")

        return row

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

        set_clauses: sql.Composable = sql.SQL(", ").join(
            sql.SQL("{} = %s").format(sql.Identifier(key)) for key in allowed
        )
        query: sql.Composed = sql.SQL(
            f"UPDATE users SET {{}}, updated_at = now() WHERE id = %s RETURNING {USER_COLUMNS}"
        ).format(set_clauses)

        try:
            with self.database.transaction(), self._cursor() as cursor:
                row: dict[str, Any] | None = cursor.execute(
                    query, [*allowed.values(), current["id"]]
                ).fetchone()
        except UniqueViolation as exception:
            raise EmailAlreadyExistsError(allowed.get("email", "")) from exception

        if row is None:
            raise UserNotFoundError(user_id)

        return row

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
        return self._fetch_by_id(
            f"UPDATE users SET {assignments}, updated_at = now() WHERE id = %s "
            f"RETURNING {USER_COLUMNS}",
            user_id,
        )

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
            row = self._fetch_user(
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
        with self._cursor() as cursor:
            row: dict[str, Any] | None = cursor.execute(
                "SELECT COUNT(1) AS quantity FROM users WHERE role = 'admin' AND NOT is_pending"
            ).fetchone()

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
        with self._cursor() as cursor:
            rows: list[dict[str, Any]] = cursor.execute(
                "SELECT id::text AS id FROM users WHERE role = 'admin' AND is_active "
                "AND NOT is_blocked AND NOT is_pending ORDER BY users.id FOR UPDATE"
            ).fetchall()

        return {row["id"] for row in rows}

    def increment_failed_attempts(self, user_id: str) -> int:
        """
        Increment failed_login_attempts by 1 and return the new value, in one statement, so two
        wrong passwords at the same moment both count.

        Args:
            user_id (str): The UUID of the user whose counter should be incremented.

        Returns:
            int: The updated failed_login_attempts count.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        row: dict[str, Any] = self._fetch_by_id(
            "UPDATE users SET failed_login_attempts = failed_login_attempts + 1 "
            "WHERE id = %s RETURNING failed_login_attempts",
            user_id,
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
        self._fetch_by_id("DELETE FROM users WHERE id = %s RETURNING id", user_id)
