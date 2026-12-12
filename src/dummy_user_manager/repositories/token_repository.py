"""
Refresh Token Repository

Data access layer for the refresh_tokens table. Only SHA-256 hashes of the tokens are stored.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from duckdb import DuckDBPyConnection


class RefreshTokenRepository:
    """
    Data access layer for the refresh_tokens table.
    """

    def __init__(self, connection: DuckDBPyConnection) -> None:
        """
        Initialize RefreshTokenRepository with an active DuckDB connection.

        Args:
            connection (DuckDBPyConnection): An active DuckDB connection.
        """
        self.connection: DuckDBPyConnection = connection

    def create(self, token_hash: str, user_id: str, expires_at: datetime) -> None:
        """
        Store a new refresh token.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            user_id (str): The UUID of the user the token belongs to.
            expires_at (datetime): When the token stops being valid (naive UTC).
        """
        self.connection.execute(
            "INSERT INTO refresh_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            [token_hash, user_id, expires_at],
        )

    def get(self, token_hash: str) -> dict[str, Any] | None:
        """
        Return a stored refresh token by its hash.

        Args:
            token_hash (str): SHA-256 hex digest of the token.

        Returns:
            dict[str, Any] | None: The token's `user_id`, `expires_at` and `revoked_at`, or None
                when no token has this hash.
        """
        row: tuple[Any, ...] | None = self.connection.execute(
            "SELECT user_id, expires_at, revoked_at FROM refresh_tokens WHERE token_hash = ?",
            [token_hash],
        ).fetchone()

        if row is None:
            return None

        return {"user_id": row[0], "expires_at": row[1], "revoked_at": row[2]}

    def revoke(self, token_hash: str, now: datetime) -> None:
        """
        Mark one refresh token as revoked, if it is not already.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            now (datetime): The revocation time (naive UTC).
        """
        self.connection.execute(
            "UPDATE refresh_tokens SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
            [now, token_hash],
        )

    def revoke_all_for_user(self, user_id: str, now: datetime) -> None:
        """
        Mark every refresh token of a user as revoked.

        Args:
            user_id (str): The UUID of the user.
            now (datetime): The revocation time (naive UTC).
        """
        self.connection.execute(
            "UPDATE refresh_tokens SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
            [now, user_id],
        )

    def delete_all_for_user(self, user_id: str) -> None:
        """
        Delete every refresh token of a user, before the user is deleted.

        Args:
            user_id (str): The UUID of the user.
        """
        self.connection.execute("DELETE FROM refresh_tokens WHERE user_id = ?", [user_id])
