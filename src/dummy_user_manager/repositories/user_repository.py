"""
User Repository

Data access layer responsible for all direct interactions with the users table.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from duckdb import DuckDBPyConnection

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    UserEmailNotFoundError,
    UserNotFoundError,
)


def _row_to_dict(cursor: DuckDBPyConnection, row: tuple[Any, ...]) -> dict[str, Any]:
    """
    Map a DuckDB result row to a dict using the cursor's column descriptions.

    Args:
        cursor (DuckDBPyConnection): The DuckDB connection after executing a query.
        row (tuple[Any, ...]): A single result row from the query.

    Returns:
        dict[str, Any]: A dict mapping column names to their values.
    """
    columns: list[str] = [column[0] for column in cursor.description]

    return dict(zip(columns, row, strict=True))


class UserRepository:
    """
    Data access layer for the users table.
    """

    def __init__(self, connection: DuckDBPyConnection) -> None:
        """
        Initialize UserRepository with an active DuckDB connection.

        Args:
            connection (DuckDBPyConnection): An active DuckDB connection.
        """
        self.connection: DuckDBPyConnection = connection

    def _email_exists(self, email: str, exclude_id: str | None = None) -> bool:
        """
        Return True if the email is already taken, optionally ignoring a specific user ID.

        Args:
            email (str): The email address to check.
            exclude_id (str | None): Optional user ID to exclude from the check (used on updates).

        Returns:
            bool: True if the email is in use by another user, False otherwise.
        """
        if exclude_id is not None:
            result: tuple[Any, ...] | None = self.connection.execute(
                "SELECT (COUNT(1)) AS quantity FROM users WHERE email = ? AND id != ?",
                [email, exclude_id],
            ).fetchone()
        else:
            result = self.connection.execute(
                "SELECT (COUNT(1)) AS quantity FROM users WHERE email = ?",
                [email],
            ).fetchone()

        return result is not None and result[0] > 0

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
        conditions: list[str] = []
        parameters: list[Any] = []

        if name is not None:
            conditions.append("name ILIKE ?")
            parameters.append(f"%{name}%")
        if email is not None:
            conditions.append("email ILIKE ?")
            parameters.append(f"%{email}%")
        if is_active is not None:
            conditions.append("is_active = ?")
            parameters.append(is_active)

        where_clause: str = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        total_row: tuple[Any, ...] | None = self.connection.execute(
            f"SELECT (COUNT(1)) AS quantity FROM users {where_clause}", parameters
        ).fetchone()
        total: int = total_row[0] if total_row is not None else 0
        rows: list[tuple[Any, ...]] = self.connection.execute(
            f"""
            SELECT
                id,
                name,
                email,
                password,
                is_active,
                is_blocked,
                failed_login_attempts,
                created_at,
                updated_at
            FROM
                users
            {where_clause}
            ORDER BY
                created_at ASC
            LIMIT ?
            OFFSET ?
            """.strip(),
            parameters + [limit, offset],
        ).fetchall()

        return [_row_to_dict(self.connection, row) for row in rows], total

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
        row: tuple[Any, ...] | None = self.connection.execute(
            """
            SELECT
                id,
                name,
                email,
                password,
                is_active,
                is_blocked,
                failed_login_attempts,
                created_at,
                updated_at
            FROM
                users
            WHERE id = ?
            """.strip(),
            [user_id],
        ).fetchone()

        if row is None:
            raise UserNotFoundError(user_id)

        return _row_to_dict(self.connection, row)

    def create(self, name: str, email: str, hashed_password: str) -> dict[str, Any]:
        """
        Insert a new user and return the created record.

        Args:
            name (str): Full name of the user.
            email (str): Email address of the user (must be unique).
            hashed_password (str): Pre-hashed password string.

        Returns:
            dict[str, Any]: The newly created user record.

        Raises:
            EmailAlreadyExistsError: If the email is already registered.
        """
        if self._email_exists(email):
            raise EmailAlreadyExistsError(email)

        user_id: str = str(uuid4())
        self.connection.execute(
            """
            INSERT INTO
                users (id, name, email, password)
            VALUES
                (?, ?, ?, ?)
            """.strip(),
            [user_id, name, email, hashed_password],
        )
        row: tuple[Any, ...] | None = self.connection.execute(
            """
            SELECT
                id,
                name,
                email,
                password,
                is_active,
                is_blocked,
                failed_login_attempts,
                created_at,
                updated_at
            FROM
                users
            WHERE email = ?
            """.strip(),
            [email],
        ).fetchone()

        if row is None:
            raise RuntimeError(f"Failed to retrieve user after insert (email={email})")

        return _row_to_dict(self.connection, row)

    def update(self, user_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """
        Apply partial field updates to a user.

        Args:
            user_id (str): The UUID of the user to update.
            fields (dict[str, Any]):
                A dict of column names to new values. Empty dict returns the user unchanged.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            EmailAlreadyExistsError: If the new email is already in use by another user.
        """
        self.get_by_id(user_id)

        # Prevent updates to protected fields that are managed by the system
        fields.pop("is_active", None)
        fields.pop("is_blocked", None)
        fields.pop("failed_login_attempts", None)
        fields.pop("created_at", None)
        fields.pop("updated_at", None)

        if not fields:
            return self.get_by_id(user_id)

        if "email" in fields:
            if self._email_exists(fields["email"], exclude_id=user_id):
                raise EmailAlreadyExistsError(fields["email"])

        set_clauses: str = ", ".join(f"{key} = ?" for key in fields)
        values: list[Any] = list(fields.values()) + [user_id]

        self.connection.execute(
            f"""
            UPDATE
                users
            SET
                {set_clauses},
                is_active = TRUE,
                is_blocked = FALSE,
                failed_login_attempts = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """.strip(),
            values,
        )

        return self.get_by_id(user_id)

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
        self.get_by_id(user_id)

        self.connection.execute(
            """
            UPDATE
                users
            SET
                is_active = FALSE,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """.strip(),
            [user_id],
        )

        return self.get_by_id(user_id)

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
        self.get_by_id(user_id)

        self.connection.execute(
            """
            UPDATE
                users
            SET
                is_active = TRUE,
                is_blocked = FALSE,
                failed_login_attempts = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """.strip(),
            [user_id],
        )

        return self.get_by_id(user_id)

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
        Return a single user by email address.

        Args:
            email (str): The email address to look up.

        Returns:
            dict[str, Any]: The user record.

        Raises:
            UserEmailNotFoundError: If no user with the given email exists.
        """
        row: tuple[Any, ...] | None = self.connection.execute(
            """
            SELECT
                id,
                name,
                email,
                password,
                is_active,
                is_blocked,
                failed_login_attempts,
                created_at,
                updated_at
            FROM
                users
            WHERE email = ?
            """.strip(),
            [email],
        ).fetchone()

        if row is None:
            raise UserEmailNotFoundError(email)

        return _row_to_dict(self.connection, row)

    def increment_failed_attempts(self, user_id: str) -> int:
        """
        Increment failed_login_attempts by 1 and return the new value.

        Args:
            user_id (str): The UUID of the user whose counter should be incremented.

        Returns:
            int: The updated failed_login_attempts count.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.get_by_id(user_id)
        self.connection.execute(
            "UPDATE users SET failed_login_attempts = failed_login_attempts + 1 WHERE id = ?",
            [user_id],
        )
        row: tuple[Any, ...] | None = self.connection.execute(
            "SELECT failed_login_attempts FROM users WHERE id = ?",
            [user_id],
        ).fetchone()

        return row[0] if row is not None else 0

    def block(self, user_id: str) -> None:
        """
        Set is_blocked to True for the given user.

        Args:
            user_id (str): The UUID of the user to block.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.get_by_id(user_id)
        self.connection.execute(
            """
            UPDATE
                users
            SET
                is_blocked = TRUE,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """.strip(),
            [user_id],
        )

    def reset_failed_attempts(self, user_id: str) -> None:
        """
        Reset failed_login_attempts to 0 for the given user.

        Args:
            user_id (str): The UUID of the user whose counter should be reset.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.get_by_id(user_id)
        self.connection.execute(
            """
            UPDATE
                users
            SET
                failed_login_attempts = 0,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """.strip(),
            [user_id],
        )

    def delete(self, user_id: str) -> None:
        """
        Delete the user record from the database.

        Args:
            user_id (str): The UUID of the user to delete.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.get_by_id(user_id)

        self.connection.execute(
            """
            DELETE FROM users WHERE id = ?
            """.strip(),
            [user_id],
        )
