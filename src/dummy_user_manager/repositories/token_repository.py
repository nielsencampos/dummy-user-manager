"""
Refresh Token Repository

Data access layer for the refresh_tokens table. Only SHA-256 hashes of the tokens are stored.

A token that a refresh exchanged is marked as revoked and stays, so that a second use of it is
recognized. A token that ends in any other way (a logout, a new password, an inactivation, a
refresh by a user who may not log in) is deleted: presented later, it is unknown.

Every write that must not interleave with a rotation of the same user's tokens (consuming one,
deleting one or all of them) first locks that user's row in `users`. The lock lasts until the
surrounding transaction ends, so a rotation that consumes a token and stores its successor in one
transaction is never split by another request that deletes them all.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from dummy_user_manager.db import Database


class RefreshTokenRepository:
    """
    Data access layer for the refresh_tokens table.
    """

    def __init__(self, database: Database) -> None:
        """
        Initialize RefreshTokenRepository with the database it borrows connections from.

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
        `Database.run()`.

        Args:
            work (Callable[[], Result]): The unit of work.

        Returns:
            Result: What the work returned.
        """
        return self.database.run(work)

    def _lock_user(self, user_id: str) -> None:
        """
        Lock a user's row until the transaction ends.

        Args:
            user_id (str): The UUID of the user.
        """
        self.database.fetch_one(
            f"SELECT id FROM users WHERE id = %s {self.database.engine.lock_row}", [UUID(user_id)]
        )

    def create(self, token_hash: str, user_id: str, expires_at: datetime) -> None:
        """
        Store a new refresh token.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            user_id (str): The UUID of the user the token belongs to.
            expires_at (datetime): When the token stops being valid (UTC).
        """
        self.database.execute(
            "INSERT INTO refresh_tokens (token_hash, user_id, expires_at) VALUES (%s, %s, %s)",
            [token_hash, UUID(user_id), expires_at],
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
        return self.database.fetch_one(
            "SELECT user_id, expires_at, revoked_at FROM refresh_tokens WHERE token_hash = %s",
            [token_hash],
        )

    def get_locked(self, token_hash: str) -> dict[str, Any] | None:
        """
        Lock the row of a token's owner until the transaction ends, and return the token as it is
        after that: whoever held the lock may have consumed or deleted it. Call it inside `run()`.

        Args:
            token_hash (str): SHA-256 hex digest of the token.

        Returns:
            dict[str, Any] | None: The token, as `get()` returns it, or None when no token has
                this hash (any more).
        """
        stored: dict[str, Any] | None = self.get(token_hash)

        if stored is None:
            return None

        self._lock_user(stored["user_id"])

        return self.get(token_hash)

    def consume(self, token_hash: str, now: datetime) -> str | None:
        """
        Revoke a refresh token only if it is still usable, and return its user.

        The owner's row is locked first, then the token is revoked by a conditional UPDATE, so of
        two requests with the same token only one gets the user back: the other waits for the
        lock, then finds the token revoked. Call it inside `transaction()` and store the next
        token in the same transaction, so the lock covers the whole rotation.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            now (datetime): The revocation time, also the expiration check (UTC).

        Returns:
            str | None: The UUID of the token's user, or None when the token is unknown, already
                revoked or expired.
        """

        def revoke_if_usable() -> str | None:
            """
            Lock the owner, then revoke the token if nobody did it first.

            Returns:
                str | None: The UUID of the owner, or None when the token was not usable.
            """
            stored: dict[str, Any] | None = self.database.fetch_one(
                "SELECT user_id FROM refresh_tokens WHERE token_hash = %s", [token_hash]
            )

            if stored is None:
                return None

            self._lock_user(stored["user_id"])

            revoked: int = self.database.execute(
                "UPDATE refresh_tokens SET revoked_at = %s "
                "WHERE token_hash = %s AND revoked_at IS NULL AND expires_at > %s",
                [now, token_hash, now],
            )

            return stored["user_id"] if revoked == 1 else None

        return self.database.run(revoke_if_usable)

    def delete(self, token_hash: str) -> None:
        """
        Delete one refresh token, whatever its state. Call it under the lock of its owner's row,
        which `consume()` takes.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
        """
        self.database.execute("DELETE FROM refresh_tokens WHERE token_hash = %s", [token_hash])

    def delete_unused(self, token_hash: str) -> None:
        """
        Delete one refresh token, unless a refresh already exchanged it: that one stays, or its
        next use would go unnoticed.

        The owner's row is locked first, so a rotation in progress ends before this looks.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
        """

        def delete() -> None:
            """
            Lock the owner, then delete the token if it is still there and was not exchanged.
            """
            if self.get_locked(token_hash) is not None:
                self.database.execute(
                    "DELETE FROM refresh_tokens WHERE token_hash = %s AND revoked_at IS NULL",
                    [token_hash],
                )

        self.database.run(delete)

    def delete_all_for_user(self, user_id: str) -> None:
        """
        Delete every refresh token of a user, the exchanged ones included: none of them can do
        anything to the sessions that come later.

        The user's row is locked first, so a rotation in progress finishes (its new token
        stored) before this runs, and that new token is deleted too.

        Args:
            user_id (str): The UUID of the user.
        """

        def delete_all() -> None:
            """
            Lock the user, then delete their tokens.
            """
            self._lock_user(user_id)
            self.database.execute("DELETE FROM refresh_tokens WHERE user_id = %s", [UUID(user_id)])

        self.database.run(delete_all)

    def delete_expired(self, user_id: str, now: datetime) -> None:
        """
        Delete a user's expired refresh tokens, revoked or not: they can never be used again.

        Args:
            user_id (str): The UUID of the user.
            now (datetime): Tokens that expired by this time go (UTC).
        """
        self.database.execute(
            "DELETE FROM refresh_tokens WHERE user_id = %s AND expires_at <= %s",
            [UUID(user_id), now],
        )
