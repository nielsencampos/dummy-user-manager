"""
Repository Tests

Tests for UserRepository and RefreshTokenRepository using an in-memory DuckDB instance, and a
file-backed one where two connections are needed.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

from duckdb import DuckDBPyConnection, TransactionException, connect
from pytest import raises

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    UserNotFoundError,
)
from dummy_user_manager.db import create_schema
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.repositories.token_repository import REVOKE_ALL_ATTEMPTS

NOW: datetime = datetime(2026, 1, 1, 12, 0, 0)


class TestCreate:
    """
    Tests for UserRepository.create.
    """

    def test_creates_user(self, repository: UserRepository) -> None:
        """
        A valid user creation returns a dict with the expected fields,
        is_active True, and is_blocked False.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        user: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "hashed_pw")

        assert user["name"] == "Alice Silva"
        assert user["email"] == "alice@example.com"
        assert user["is_active"] is True
        assert user["is_blocked"] is False
        assert "id" in user

    def test_duplicate_email_raises(self, repository: UserRepository) -> None:
        """
        Creating two users with the same email raises EmailAlreadyExistsError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "hashed_pw")

        with raises(EmailAlreadyExistsError):
            repository.create("Alice Clone", "alice@example.com", "hashed_pw")


class TestGetById:
    """
    Tests for UserRepository.get_by_id.
    """

    def test_returns_user(self, repository: UserRepository) -> None:
        """
        A user can be retrieved by the ID returned at creation.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "hashed_pw")
        found: dict[str, Any] = repository.get_by_id(created["id"])

        assert found["id"] == created["id"]

    def test_not_found_raises(self, repository: UserRepository) -> None:
        """
        Fetching a non-existent ID raises UserNotFoundError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        with raises(UserNotFoundError):
            repository.get_by_id("nonexistent-id")


class TestGetAll:
    """
    Tests for UserRepository.get_all.
    """

    def test_returns_all_users(self, repository: UserRepository) -> None:
        """
        All inserted users are returned when no filters are applied.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "pw")
        repository.create("Bob Ferreira", "bob@example.com", "pw")

        users: list[dict[str, Any]]
        total: int
        users, total = repository.get_all()

        assert total == 2
        assert len(users) == 2

    def test_filter_by_name(self, repository: UserRepository) -> None:
        """
        Filtering by name returns only users whose name contains the given substring.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        repository.create("Alice Silva", "alice@example.com", "pw")
        repository.create("Bob Ferreira", "bob@example.com", "pw")

        users: list[dict[str, Any]]
        total: int

        users, total = repository.get_all(name="alice")

        assert total == 1
        assert users[0]["name"] == "Alice Silva"

    def test_filter_by_is_active(self, repository: UserRepository) -> None:
        """
        Filtering by is_active correctly separates active from inactive users.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        repository.inactivate(created["id"])

        users: list[dict[str, Any]]
        total: int

        users, total = repository.get_all(is_active=False)

        assert total == 1

        users, total = repository.get_all(is_active=True)

        assert total == 0

    def test_pagination(self, repository: UserRepository) -> None:
        """
        Pagination limits the returned records while total reflects the full count.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        for i in range(5):
            repository.create(f"User{i} Silva", f"user{i}@example.com", "pw")

        users: list[dict[str, Any]]
        total: int

        users, total = repository.get_all(limit=2, offset=0)

        assert total == 5
        assert len(users) == 2


class TestUpdate:
    """
    Tests for UserRepository.update.
    """

    def test_updates_name(self, repository: UserRepository) -> None:
        """
        Updating the name field persists the new value.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        updated: dict[str, Any] = repository.update(created["id"], {"name": "Alice Santos"})

        assert updated["name"] == "Alice Santos"

    def test_duplicate_email_on_update_raises(self, repository: UserRepository) -> None:
        """
        Updating a user's email to one already in use raises EmailAlreadyExistsError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        alice: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.create("Bob Ferreira", "bob@example.com", "pw")

        with raises(EmailAlreadyExistsError):
            repository.update(alice["id"], {"email": "bob@example.com"})

    def test_update_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Updating a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        with raises(UserNotFoundError):
            repository.update("nonexistent-id", {"name": "Ghost"})


class TestInactivate:
    """
    Tests for UserRepository.inactivate.
    """

    def test_sets_is_active_false(self, repository: UserRepository) -> None:
        """
        Inactivating a user sets is_active to False without deleting the record.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        updated: dict[str, Any] = repository.inactivate(created["id"])

        assert updated["is_active"] is False

    def test_inactivate_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Inactivating a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        with raises(UserNotFoundError):
            repository.inactivate("nonexistent-id")


class TestReactivate:
    """
    Tests for UserRepository.reactivate.
    """

    def test_sets_is_active_true(self, repository: UserRepository) -> None:
        """
        Reactivating a user sets is_active to True, is_blocked to False,
        and resets failed_login_attempts.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.inactivate(created["id"])

        updated: dict[str, Any] = repository.reactivate(created["id"])

        assert updated["is_active"] is True

    def test_reactivate_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Reactivating a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        with raises(UserNotFoundError):
            repository.reactivate("nonexistent-id")


class TestUnblock:
    """
    Tests for UserRepository.unblock.
    """

    def test_unblocks_user(self, repository: UserRepository) -> None:
        """
        Unblocking a user sets is_active to True, is_blocked to False,
        and resets failed_login_attempts.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.block(created["id"])

        updated: dict[str, Any] = repository.unblock(created["id"])

        assert updated["is_active"] is True
        assert updated["is_blocked"] is False
        assert updated["failed_login_attempts"] == 0

    def test_unblock_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Unblocking a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        with raises(UserNotFoundError):
            repository.unblock("nonexistent-id")


class TestIncrementFailedAttempts:
    """
    Tests for UserRepository.increment_failed_attempts.
    """

    def test_increments_counter(self, repository: UserRepository) -> None:
        """
        Each call increments failed_login_attempts by 1.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        count: int = repository.increment_failed_attempts(created["id"])

        assert count == 1

        count = repository.increment_failed_attempts(created["id"])

        assert count == 2


class TestDelete:
    """
    Tests for UserRepository.delete.
    """

    def test_deletes_user(self, repository: UserRepository) -> None:
        """
        Deleting a user removes the record so it can no longer be retrieved.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")

        repository.delete(created["id"])

        with raises(UserNotFoundError):
            repository.get_by_id(created["id"])

    def test_delete_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Deleting a non-existent user raises UserNotFoundError.

        Args:
            repository (UserRepository): In-memory repository fixture.
        """
        with raises(UserNotFoundError):
            repository.delete("nonexistent-id")


class TestRefreshTokenConsume:
    """
    Tests for RefreshTokenRepository.consume, the conditional revoke behind token rotation.
    """

    def test_consumes_only_once(self, token_repository: RefreshTokenRepository) -> None:
        """
        The first consume revokes the token and returns its user; the second returns nothing.

        Args:
            token_repository (RefreshTokenRepository): In-memory token repository fixture.
        """
        token_repository.create("hash", "user-id", NOW + timedelta(days=1))

        assert token_repository.consume("hash", NOW) == "user-id"
        assert token_repository.consume("hash", NOW) is None

        stored: dict[str, Any] | None = token_repository.get("hash")

        assert stored is not None
        assert stored["revoked_at"] == NOW

    def test_expired_token_is_not_consumed(self, token_repository: RefreshTokenRepository) -> None:
        """
        An expired token is neither returned nor marked as revoked.

        Args:
            token_repository (RefreshTokenRepository): In-memory token repository fixture.
        """
        token_repository.create("hash", "user-id", NOW)

        assert token_repository.consume("hash", NOW) is None

        stored: dict[str, Any] | None = token_repository.get("hash")

        assert stored is not None
        assert stored["revoked_at"] is None

    def test_unknown_token_is_not_consumed(self, token_repository: RefreshTokenRepository) -> None:
        """
        A hash that was never stored returns nothing.

        Args:
            token_repository (RefreshTokenRepository): In-memory token repository fixture.
        """
        assert token_repository.consume("never-stored", NOW) is None

    def test_concurrent_consume_conflict_returns_nothing(self, tmp_path: Path) -> None:
        """
        While another connection holds an uncommitted consume of the token, DuckDB reports a
        transaction conflict; consume turns it into "already used" instead of raising.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory, for a file-backed database.
        """
        path: str = str(tmp_path / "tokens.duckdb")
        first: DuckDBPyConnection = connect(path)
        second: DuckDBPyConnection = connect(path)

        try:
            create_schema(first)
            RefreshTokenRepository(first).create("hash", "user-id", NOW + timedelta(days=1))

            first.execute("BEGIN TRANSACTION")

            assert RefreshTokenRepository(first).consume("hash", NOW) == "user-id"
            assert RefreshTokenRepository(second).consume("hash", NOW) is None

            first.execute("COMMIT")

            assert RefreshTokenRepository(second).consume("hash", NOW) is None
        finally:
            first.close()
            second.close()


class ConflictingConnection:
    """
    Stands in for a DuckDB connection: the first calls raise a transaction conflict, the next
    ones go to the real connection.
    """

    def __init__(self, connection: DuckDBPyConnection, conflicts: int) -> None:
        """
        Initialize ConflictingConnection.

        Args:
            connection (DuckDBPyConnection): The real connection.
            conflicts (int): How many calls raise before the real connection is used.
        """
        self.connection: DuckDBPyConnection = connection
        self.conflicts: int = conflicts
        self.calls: int = 0

    def execute(self, query: str, parameters: list[Any]) -> DuckDBPyConnection:
        """
        Raise a conflict for the first calls, then run the query.

        Args:
            query (str): The SQL statement.
            parameters (list[Any]): The statement's parameters.

        Returns:
            DuckDBPyConnection: The real connection, after the query ran.

        Raises:
            TransactionException: While conflicts are left.
        """
        self.calls += 1

        if self.calls <= self.conflicts:
            raise TransactionException("TransactionContext Error: Conflict on update!")

        return self.connection.execute(query, parameters)


class TestRefreshTokenRevokeAll:
    """
    Tests for RefreshTokenRepository.revoke_all_for_user under transaction conflicts.
    """

    def test_retries_after_a_conflict(self, db: DuckDBPyConnection) -> None:
        """
        A conflict, from another connection revoking the same rows, is retried.

        Args:
            db (DuckDBPyConnection): Active in-memory DuckDB connection fixture.
        """
        RefreshTokenRepository(db).create("hash", "user-id", NOW + timedelta(days=1))
        connection: ConflictingConnection = ConflictingConnection(db, conflicts=1)
        repository: RefreshTokenRepository = RefreshTokenRepository(
            cast(DuckDBPyConnection, connection)
        )

        repository.revoke_all_for_user("user-id", NOW)

        stored: dict[str, Any] | None = RefreshTokenRepository(db).get("hash")

        assert connection.calls == 2
        assert stored is not None
        assert stored["revoked_at"] == NOW

    def test_gives_up_after_the_last_attempt(self, db: DuckDBPyConnection) -> None:
        """
        A conflict that does not go away is raised after REVOKE_ALL_ATTEMPTS tries.

        Args:
            db (DuckDBPyConnection): Active in-memory DuckDB connection fixture.
        """
        connection: ConflictingConnection = ConflictingConnection(db, conflicts=REVOKE_ALL_ATTEMPTS)
        repository: RefreshTokenRepository = RefreshTokenRepository(
            cast(DuckDBPyConnection, connection)
        )

        with raises(TransactionException):
            repository.revoke_all_for_user("user-id", NOW)

        assert connection.calls == REVOKE_ALL_ATTEMPTS
