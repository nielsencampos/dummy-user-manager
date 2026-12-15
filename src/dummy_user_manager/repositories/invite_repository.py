"""
Invite Repository

Data access layer for the user_invites table: at most one invite per user, stored as a SHA-256
hash. An invite that was used, replaced or cancelled is deleted, so it is the same as an unknown
one.

Every write happens under the lock on the user's row (`UserRepository.lock()`, or an UPDATE of it),
taken first.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from psycopg.rows import dict_row

from dummy_user_manager.db import Database


class InviteRepository:
    """
    Data access layer for the user_invites table.
    """

    def __init__(self, database: Database) -> None:
        """
        Initialize InviteRepository with the database it borrows connections from.

        Args:
            database (Database): Lends a connection per unit of work.
        """
        self.database: Database = database

    def get(self, invite_hash: str) -> dict[str, Any] | None:
        """
        Return an invite by its hash.

        Args:
            invite_hash (str): SHA-256 hex digest of the invite.

        Returns:
            dict[str, Any] | None: The invite's `user_id` and `expires_at`, or None when no invite
                has this hash.
        """
        with (
            self.database.connection() as connection,
            connection.cursor(row_factory=dict_row) as cursor,
        ):
            return cursor.execute(
                "SELECT user_id::text AS user_id, expires_at FROM user_invites "
                "WHERE invite_hash = %s",
                [invite_hash],
            ).fetchone()

    def replace(self, user_id: str, invite_hash: str, expires_at: datetime) -> None:
        """
        Store a user's new invite in place of the one they had, if any. Call it inside a
        transaction that holds the lock on the user's row.

        Args:
            user_id (str): The UUID of the user.
            invite_hash (str): SHA-256 hex digest of the invite.
            expires_at (datetime): When the invite stops being valid (UTC).
        """
        self.delete(user_id)

        with self.database.connection() as connection:
            connection.execute(
                "INSERT INTO user_invites (user_id, invite_hash, expires_at) VALUES (%s, %s, %s)",
                [user_id, invite_hash, expires_at],
            )

    def consume(self, invite_hash: str, now: datetime) -> bool:
        """
        Delete an invite only if it is still usable. Call it inside a transaction that holds the
        lock on the user's row.

        Args:
            invite_hash (str): SHA-256 hex digest of the invite.
            now (datetime): The time of the use, for the expiration check (UTC).

        Returns:
            bool: True if it was deleted, False if it is gone or expired.
        """
        with self.database.connection() as connection:
            return (
                connection.execute(
                    "DELETE FROM user_invites WHERE invite_hash = %s AND expires_at > %s",
                    [invite_hash, now],
                ).rowcount
                == 1
            )

    def delete(self, user_id: str) -> None:
        """
        Delete a user's invite, if they have one.

        Args:
            user_id (str): The UUID of the user.
        """
        with self.database.connection() as connection:
            connection.execute("DELETE FROM user_invites WHERE user_id = %s", [user_id])
