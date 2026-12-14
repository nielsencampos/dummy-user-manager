"""
Refresh Token Repository

Data access layer for the refresh_tokens table. Only SHA-256 hashes of the tokens are stored.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Final

from duckdb import DuckDBPyConnection, TransactionException

# Revoking every token of a user conflicts when another connection is revoking the same rows at
# that moment (two requests reusing the same token). The UPDATE is idempotent, so it is retried.
REVOKE_ALL_ATTEMPTS: Final[int] = 5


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

    def consume(self, token_hash: str, now: datetime) -> str | None:
        """
        Revoke a refresh token only if it is still usable, in one statement, and return its user.

        The check and the revocation are the same conditional UPDATE, so of two requests with the
        same token only one gets the user back. DuckDB uses optimistic concurrency: a connection
        that updates the row while another one has an uncommitted change to it gets a transaction
        conflict instead of zero rows. Both mean someone else used the token first.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            now (datetime): The revocation time, also the expiration check (naive UTC).

        Returns:
            str | None: The UUID of the token's user, or None when the token is unknown, already
                revoked, expired, or being revoked by another connection right now.
        """
        try:
            row: tuple[Any, ...] | None = self.connection.execute(
                "UPDATE refresh_tokens SET revoked_at = ? "
                "WHERE token_hash = ? AND revoked_at IS NULL AND expires_at > ? "
                "RETURNING user_id",
                [now, token_hash, now],
            ).fetchone()
        except TransactionException:
            return None

        if row is None:
            return None

        return row[0]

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

        A transaction conflict means another connection is writing the same rows right now; the
        statement is run again, up to REVOKE_ALL_ATTEMPTS times, against the committed state.

        Args:
            user_id (str): The UUID of the user.
            now (datetime): The revocation time (naive UTC).

        Raises:
            TransactionException: If every attempt conflicts.
        """
        for attempt in range(1, REVOKE_ALL_ATTEMPTS + 1):
            try:
                self.connection.execute(
                    "UPDATE refresh_tokens SET revoked_at = ? "
                    "WHERE user_id = ? AND revoked_at IS NULL",
                    [now, user_id],
                )

                return
            except TransactionException:
                if attempt == REVOKE_ALL_ATTEMPTS:
                    raise

    def delete_all_for_user(self, user_id: str) -> None:
        """
        Delete every refresh token of a user, before the user is deleted.

        Args:
            user_id (str): The UUID of the user.
        """
        self.connection.execute("DELETE FROM refresh_tokens WHERE user_id = ?", [user_id])
