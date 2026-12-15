"""
Personal Token Repository

Data access layer for the personal_access_tokens table. Only SHA-256 hashes of the tokens are
stored, and no query but the authentication one finds a token without its owner's ID.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final, LiteralString
from uuid import UUID

from psycopg.rows import dict_row

from dummy_user_manager.db import Database

from .user_repository import parse_uuid

# What the owner may see: never the hash.
TOKEN_COLUMNS: Final[LiteralString] = (
    "id::text AS id, name, scope, created_at, expires_at, last_used_at"
)


class PersonalTokenRepository:
    """
    Data access layer for the personal_access_tokens table.
    """

    def __init__(self, database: Database) -> None:
        """
        Initialize PersonalTokenRepository with the database it borrows connections from.

        Args:
            database (Database): Lends a connection per unit of work.
        """
        self.database: Database = database

    def create(
        self, user_id: str, name: str, token_hash: str, scope: str, expires_at: datetime
    ) -> dict[str, Any]:
        """
        Store a new token.

        Args:
            user_id (str): The UUID of the token's owner.
            name (str): What the owner calls the token.
            token_hash (str): SHA-256 hex digest of the token.
            scope (str): `read` or `read:write`.
            expires_at (datetime): When the token stops being valid (UTC).

        Returns:
            dict[str, Any]: The stored token, without its hash.
        """
        with (
            self.database.connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            row: dict[str, Any] | None = cursor.execute(
                "INSERT INTO personal_access_tokens (user_id, name, token_hash, scope, expires_at) "
                f"VALUES (%s, %s, %s, %s, %s) RETURNING {TOKEN_COLUMNS}",
                [user_id, name, token_hash, scope, expires_at],
            ).fetchone()

        assert row is not None  # INSERT ... RETURNING gives the row or raises

        return row

    def get_by_hash(self, token_hash: str) -> dict[str, Any] | None:
        """
        Return what authentication needs to know about a token.

        Args:
            token_hash (str): SHA-256 hex digest of the token.

        Returns:
            dict[str, Any] | None: The token's `id`, `user_id`, `scope`, `expires_at`,
                `revoked_at` and `last_used_at`, or None when no token has this hash.
        """
        with (
            self.database.connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            return cursor.execute(
                "SELECT id::text AS id, user_id::text AS user_id, scope, expires_at, revoked_at, "
                "last_used_at FROM personal_access_tokens WHERE token_hash = %s",
                [token_hash],
            ).fetchone()

    def get_all(self, user_id: str) -> list[dict[str, Any]]:
        """
        Return a user's tokens that were not revoked, oldest first, expired ones included.

        Args:
            user_id (str): The UUID of the owner.

        Returns:
            list[dict[str, Any]]: The tokens, without their hashes.
        """
        with (
            self.database.connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            return cursor.execute(
                f"SELECT {TOKEN_COLUMNS} FROM personal_access_tokens "
                "WHERE user_id = %s AND revoked_at IS NULL ORDER BY created_at ASC, id ASC",
                [user_id],
            ).fetchall()

    def count(self, user_id: str) -> int:
        """
        Count every stored token of a user.

        Args:
            user_id (str): The UUID of the owner.

        Returns:
            int: How many there are. Right after `delete_unusable()`, all of them are usable.
        """
        with self.database.connection() as connection:
            row: tuple[Any, ...] | None = connection.execute(
                "SELECT COUNT(1) FROM personal_access_tokens WHERE user_id = %s", [user_id]
            ).fetchone()

        return row[0] if row is not None else 0

    def delete_unusable(self, user_id: str, now: datetime) -> None:
        """
        Delete a user's expired and revoked tokens: they can never be used again.

        Args:
            user_id (str): The UUID of the owner.
            now (datetime): Tokens that expired by this time go (UTC).
        """
        with self.database.connection() as connection:
            connection.execute(
                "DELETE FROM personal_access_tokens "
                "WHERE user_id = %s AND (expires_at <= %s OR revoked_at IS NOT NULL)",
                [user_id, now],
            )

    def revoke(self, user_id: str, token_id: str, now: datetime) -> bool:
        """
        Mark one of a user's tokens as revoked.

        Args:
            user_id (str): The UUID of the owner; a token of anyone else is not found.
            token_id (str): The UUID of the token.
            now (datetime): The revocation time (UTC).

        Returns:
            bool: True if it was revoked, False if the user has no such token or it already was.
        """
        parsed: UUID | None = parse_uuid(token_id)

        if parsed is None:
            return False

        with self.database.connection() as connection:
            return (
                connection.execute(
                    "UPDATE personal_access_tokens SET revoked_at = %s "
                    "WHERE id = %s AND user_id = %s AND revoked_at IS NULL",
                    [now, parsed, user_id],
                ).rowcount
                == 1
            )

    def record_use(self, token_id: str, now: datetime, stale: datetime) -> None:
        """
        Store the time of a token's last use, unless a request just did. It writes only the
        token's row: the owner's is neither changed nor locked.

        Args:
            token_id (str): The UUID of the token.
            now (datetime): The time of the use (UTC).
            stale (datetime): A last use stored after this time is recent enough to keep (UTC).
        """
        with self.database.connection() as connection:
            connection.execute(
                "UPDATE personal_access_tokens SET last_used_at = %s "
                "WHERE id = %s AND (last_used_at IS NULL OR last_used_at <= %s)",
                [now, token_id, stale],
            )
