"""
User Repository

Data access layer responsible for all direct interactions with the users table.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from duckdb import DuckDBPyConnection

from dummy_user_manager.core.exceptions import (
    EmailAlreadyExistsError,
    UserNotFoundError,
)


def _row_to_dict(cursor: DuckDBPyConnection, row: tuple[Any, ...]) -> dict[str, Any]:
    """
    Map a DuckDB result row to a dict using the cursor's column descriptions.

    Args:
        cursor: The DuckDB connection after executing a query.
        row: A single result row from the query.

    Returns:
        dict[str, Any]: A dict mapping column names to their values.
    """
    columns: list[str] = [desc[0] for desc in cursor.description]

    return dict(zip(columns, row, strict=True))


class UserRepository:
    """
    Data access layer for the users table.
    """

    def __init__(self, conn: DuckDBPyConnection) -> None:
        """
        Initialize UserRepository with an active DuckDB connection.

        Args:
            conn: An active DuckDB connection.
        """
        self.conn: DuckDBPyConnection = conn

    def _email_exists(self, email: str, exclude_id: str | None = None) -> bool:
        """
        Return True if the email is already taken, optionally ignoring a specific user ID.

        Args:
            email: The email address to check.
            exclude_id: Optional user ID to exclude from the check (used on updates).

        Returns:
            bool: True if the email is in use by another user, False otherwise.
        """
        if exclude_id is not None:
            result: tuple[Any, ...] | None = self.conn.execute(
                "SELECT (COUNT(1)) AS quantity FROM users WHERE email = ? AND id != ?",
                [email, exclude_id],
            ).fetchone()
        else:
            result = self.conn.execute(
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
            limit: Maximum number of records to return.
            offset: Number of records to skip before returning results.
            name: Optional partial name filter (case-insensitive).
            email: Optional partial email filter (case-insensitive).
            is_active: Optional filter by active status.

        Returns:
            tuple[list[dict[str, Any]], int]: A list of user dicts and the total matching count.
        """
        conditions: list[str] = []
        params: list[Any] = []

        if name is not None:
            conditions.append("name ILIKE ?")
            params.append(f"%{name}%")
        if email is not None:
            conditions.append("email ILIKE ?")
            params.append(f"%{email}%")
        if is_active is not None:
            conditions.append("is_active = ?")
            params.append(is_active)

        where_clause: str = f"WHERE {' AND '.join(conditions)}" if conditions else ""

        total_row: tuple[Any, ...] | None = self.conn.execute(
            f"SELECT (COUNT(1)) AS quantity FROM users {where_clause}", params
        ).fetchone()
        total: int = total_row[0] if total_row is not None else 0

        rows: list[tuple[Any, ...]] = self.conn.execute(
            f"SELECT id, name, email, password, is_active, created_at, updated_at "
            f"FROM users {where_clause} ORDER BY created_at LIMIT ? OFFSET ?",
            params + [limit, offset],
        ).fetchall()

        return [_row_to_dict(self.conn, r) for r in rows], total

    def get_by_id(self, user_id: str) -> dict[str, Any]:
        """
        Return a single user by ID.

        Args:
            user_id: The UUID of the user to retrieve.

        Returns:
            dict[str, Any]: The user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        row: tuple[Any, ...] | None = self.conn.execute(
            "SELECT id, name, email, password, is_active, created_at, updated_at "
            "FROM users WHERE id = ?",
            [user_id],
        ).fetchone()

        if row is None:
            raise UserNotFoundError(user_id)

        return _row_to_dict(self.conn, row)

    def create(self, name: str, email: str, hashed_password: str) -> dict[str, Any]:
        """
        Insert a new user and return the created record.

        Args:
            name: Full name of the user.
            email: Email address of the user (must be unique).
            hashed_password: Pre-hashed password string.

        Returns:
            dict[str, Any]: The newly created user record.

        Raises:
            EmailAlreadyExistsError: If the email is already registered.
        """
        if self._email_exists(email):
            raise EmailAlreadyExistsError(email)

        user_id: str = str(uuid4())
        now: datetime = datetime.now(UTC)
        self.conn.execute(
            "INSERT INTO users (id, name, email, password, is_active, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, true, ?, ?)",
            [user_id, name, email, hashed_password, now, now],
        )
        row: tuple[Any, ...] | None = self.conn.execute(
            "SELECT id, name, email, password, is_active, created_at, updated_at "
            "FROM users WHERE email = ?",
            [email],
        ).fetchone()

        if row is None:
            raise RuntimeError(f"Failed to retrieve user after insert (email={email})")

        return _row_to_dict(self.conn, row)

    def update(self, user_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        """
        Apply partial field updates to a user.

        Args:
            user_id: The UUID of the user to update.
            fields: A dict of column names to new values. Empty dict returns the user unchanged.

        Returns:
            dict[str, Any]: The updated user record.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
            EmailAlreadyExistsError: If the new email is already in use by another user.
        """
        self.get_by_id(user_id)

        if not fields:
            return self.get_by_id(user_id)

        if "email" in fields:
            if self._email_exists(fields["email"], exclude_id=user_id):
                raise EmailAlreadyExistsError(fields["email"])

        set_clauses: str = ", ".join(f"{k} = ?" for k in fields)
        values: list[Any] = list(fields.values()) + [user_id]

        self.conn.execute(
            f"UPDATE users SET {set_clauses} WHERE id = ?",
            values,
        )

        return self.get_by_id(user_id)

    def inactivate(self, user_id: str) -> dict[str, Any]:
        """
        Set is_active to False for the given user.

        Args:
            user_id: The UUID of the user to inactivate.

        Returns:
            dict[str, Any]: The updated user record with is_active set to False.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.get_by_id(user_id)
        now: datetime = datetime.now(UTC)
        self.conn.execute(
            "UPDATE users SET is_active = false, updated_at = ? WHERE id = ?",
            [now, user_id],
        )

        return self.get_by_id(user_id)

    def reactivate(self, user_id: str) -> dict[str, Any]:
        """
        Set is_active to True for the given user.

        Args:
            user_id: The UUID of the user to reactivate.

        Returns:
            dict[str, Any]: The updated user record with is_active set to True.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.get_by_id(user_id)
        now: datetime = datetime.now(UTC)
        self.conn.execute(
            "UPDATE users SET is_active = true, updated_at = ? WHERE id = ?",
            [now, user_id],
        )

        return self.get_by_id(user_id)

    def delete(self, user_id: str) -> None:
        """
        Delete the user record from the database.

        Args:
            user_id: The UUID of the user to delete.

        Raises:
            UserNotFoundError: If no user with the given ID exists.
        """
        self.get_by_id(user_id)
        self.conn.execute("DELETE FROM users WHERE id = ?", [user_id])
