"""
User Service Tests

Tests for UserService business logic using an in-memory DuckDB instance.
"""

from __future__ import annotations

from pytest import raises

from dummy_user_manager.core.exceptions import EmailAlreadyExistsError, UserNotFoundError
from dummy_user_manager.schemas.user import UserCreate, UserResponse, UserUpdate
from dummy_user_manager.services.user_service import UserService


class TestCreateUser:
    """
    Tests for UserService.create_user.
    """
    def test_creates_and_returns_response(self, service: UserService) -> None:
        """
        Creating a user returns a UserResponse with the correct fields and is_active True.
        """
        payload: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="Secret@123"
        )
        response: UserResponse = service.create_user(payload)
        assert response.name == "Alice Silva"
        assert response.email == "alice@example.com"
        assert response.is_active is True

    def test_password_is_not_exposed(self, service: UserService) -> None:
        """
        The password field is never present on the returned UserResponse.
        """
        payload: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="Secret@123"
        )
        response: UserResponse = service.create_user(payload)
        assert not hasattr(response, "password")

    def test_duplicate_email_raises(self, service: UserService) -> None:
        """
        Creating two users with the same email raises EmailAlreadyExistsError.
        """
        payload: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="Secret@123"
        )
        service.create_user(payload)
        with raises(EmailAlreadyExistsError):
            service.create_user(payload)


class TestGetUser:
    """
    Tests for UserService.get_user.
    """
    def test_returns_user(self, service: UserService) -> None:
        """
        A user can be retrieved by the ID returned at creation.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        found: UserResponse = service.get_user(created.id)
        assert found.id == created.id

    def test_not_found_raises(self, service: UserService) -> None:
        """
        Fetching a non-existent ID raises UserNotFoundError.
        """
        with raises(UserNotFoundError):
            service.get_user("nonexistent-id")


class TestUpdateUser:
    """
    Tests for UserService.update_user.
    """
    def test_updates_name(self, service: UserService) -> None:
        """
        Updating the name field persists the new value in the response.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        updated: UserResponse = service.update_user(created.id, UserUpdate(name="Alice Santos"))
        assert updated.name == "Alice Santos"

    def test_empty_payload_returns_unchanged(self, service: UserService) -> None:
        """
        Updating with an empty payload leaves all fields unchanged.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        updated: UserResponse = service.update_user(created.id, UserUpdate())
        assert updated.name == created.name
        assert updated.email == created.email


class TestInactivateUser:
    """
    Tests for UserService.inactivate_user.
    """
    def test_inactivates_user(self, service: UserService) -> None:
        """
        Inactivating a user sets is_active to False without deleting the record.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        updated: UserResponse = service.inactivate_user(created.id)
        assert updated.is_active is False


class TestReactivateUser:
    """
    Tests for UserService.reactivate_user.
    """

    def test_reactivates_user(self, service: UserService) -> None:
        """
        Reactivating an inactive user sets is_active back to True.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        service.inactivate_user(created.id)
        updated: UserResponse = service.reactivate_user(created.id)
        assert updated.is_active is True


class TestDeleteUser:
    """
    Tests for UserService.delete_user.
    """
    def test_deletes_user(self, service: UserService) -> None:
        """
        Deleting a user removes the record so it can no longer be retrieved.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        service.delete_user(created.id)
        with raises(UserNotFoundError):
            service.get_user(created.id)
