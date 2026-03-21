"""
User Repository Tests

Tests for UserRepository using an in-memory DuckDB instance.
"""

from __future__ import annotations

from typing import Any

from pytest import raises

from dummy_user_manager.core.exceptions import EmailAlreadyExistsError, UserNotFoundError
from dummy_user_manager.repositories.user_repository import UserRepository


class TestCreate:
    """
    Tests for UserRepository.create.
    """
    def test_creates_user(self, repository: UserRepository) -> None:
        """
        A valid user creation returns a dict with the expected fields and is_active True.
        """
        user: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "hashed_pw")
        assert user["name"] == "Alice Silva"
        assert user["email"] == "alice@example.com"
        assert user["is_active"] is True
        assert "id" in user

    def test_duplicate_email_raises(self, repository: UserRepository) -> None:
        """
        Creating two users with the same email raises EmailAlreadyExistsError.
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
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "hashed_pw")
        found: dict[str, Any] = repository.get_by_id(created["id"])
        assert found["id"] == created["id"]

    def test_not_found_raises(self, repository: UserRepository) -> None:
        """
        Fetching a non-existent ID raises UserNotFoundError.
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
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        updated: dict[str, Any] = repository.update(created["id"], {"name": "Alice Santos"})
        assert updated["name"] == "Alice Santos"

    def test_duplicate_email_on_update_raises(self, repository: UserRepository) -> None:
        """
        Updating a user's email to one already in use raises EmailAlreadyExistsError.
        """
        alice: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        repository.create("Bob Ferreira", "bob@example.com", "pw")
        with raises(EmailAlreadyExistsError):
            repository.update(alice["id"], {"email": "bob@example.com"})

    def test_update_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Updating a non-existent user raises UserNotFoundError.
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
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        updated: dict[str, Any] = repository.inactivate(created["id"])
        assert updated["is_active"] is False

    def test_inactivate_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Inactivating a non-existent user raises UserNotFoundError.
        """
        with raises(UserNotFoundError):
            repository.inactivate("nonexistent-id")


class TestReactivate:
    """
    Tests for UserRepository.reactivate.
    """

    def test_sets_is_active_true(self, repository: UserRepository) -> None:
        """
        Reactivating an inactive user sets is_active back to True.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        repository.inactivate(created["id"])
        updated: dict[str, Any] = repository.reactivate(created["id"])
        assert updated["is_active"] is True

    def test_reactivate_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Reactivating a non-existent user raises UserNotFoundError.
        """
        with raises(UserNotFoundError):
            repository.reactivate("nonexistent-id")


class TestDelete:
    """
    Tests for UserRepository.delete.
    """
    def test_deletes_user(self, repository: UserRepository) -> None:
        """
        Deleting a user removes the record so it can no longer be retrieved.
        """
        created: dict[str, Any] = repository.create("Alice Silva", "alice@example.com", "pw")
        repository.delete(created["id"])
        with raises(UserNotFoundError):
            repository.get_by_id(created["id"])

    def test_delete_nonexistent_raises(self, repository: UserRepository) -> None:
        """
        Deleting a non-existent user raises UserNotFoundError.
        """
        with raises(UserNotFoundError):
            repository.delete("nonexistent-id")
