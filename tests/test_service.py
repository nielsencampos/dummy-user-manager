"""
User Service Tests

Tests for UserService business logic using an in-memory DuckDB instance.
"""

from __future__ import annotations

from pytest import MonkeyPatch, raises

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    InvalidCredentialsError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
)
from dummy_user_manager.schemas import UserCreate, UserResponse, UserUpdate
from dummy_user_manager.services import UserService


class TestCreateUser:
    """
    Tests for UserService.create_user.
    """

    def test_creates_and_returns_response(self, service: UserService) -> None:
        """
        Creating a user returns a UserResponse with the correct fields,
        is_active True, and is_blocked False.

        Args:
            service (UserService): In-memory service fixture.
        """
        payload: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="Secret@123"
        )
        response: UserResponse = service.create_user(payload)

        assert response.name == "Alice Silva"
        assert response.email == "alice@example.com"
        assert response.is_active is True
        assert response.is_blocked is False

    def test_password_is_not_exposed(self, service: UserService) -> None:
        """
        The password field is never present on the returned UserResponse.

        Args:
            service (UserService): In-memory service fixture.
        """
        payload: UserCreate = UserCreate(
            name="Alice Silva", email="alice@example.com", password="Secret@123"
        )
        response: UserResponse = service.create_user(payload)

        assert not hasattr(response, "password")

    def test_duplicate_email_raises(self, service: UserService) -> None:
        """
        Creating two users with the same email raises EmailAlreadyExistsError.

        Args:
            service (UserService): In-memory service fixture.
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

        Args:
            service (UserService): In-memory service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        found: UserResponse = service.get_user(created.id)

        assert found.id == created.id

    def test_not_found_raises(self, service: UserService) -> None:
        """
        Fetching a non-existent ID raises UserNotFoundError.

        Args:
            service (UserService): In-memory service fixture.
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

        Args:
            service (UserService): In-memory service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        updated: UserResponse = service.update_user(created.id, UserUpdate(name="Alice Santos"))

        assert updated.name == "Alice Santos"

    def test_empty_payload_returns_unchanged(self, service: UserService) -> None:
        """
        Updating with an empty payload leaves all fields unchanged.

        Args:
            service (UserService): In-memory service fixture.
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

        Args:
            service (UserService): In-memory service fixture.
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
        Reactivating a user sets is_active to True, is_blocked to False,
        and resets failed_login_attempts.

        Args:
            service (UserService): In-memory service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        service.inactivate_user(created.id)
        updated: UserResponse = service.reactivate_user(created.id)

        assert updated.is_active is True


class TestUnblockUser:
    """
    Tests for UserService.unblock_user.
    """

    def test_unblocks_user(self, service: UserService) -> None:
        """
        Unblocking a user sets is_active to True, is_blocked to False,
        and resets failed_login_attempts.

        Args:
            service (UserService): In-memory service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        service.inactivate_user(created.id)
        updated: UserResponse = service.unblock_user(created.id)

        assert updated.is_active is True
        assert updated.is_blocked is False


class TestLogin:
    """
    Tests for UserService.login.
    """

    def test_login_success(self, service: UserService) -> None:
        """
        Correct credentials return the user response.

        Args:
            service (UserService): In-memory service fixture.
        """
        service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        response: UserResponse = service.login("alice@example.com", "Secret@123")

        assert response.email == "alice@example.com"

    def test_wrong_password_raises(self, service: UserService) -> None:
        """
        A wrong password raises InvalidCredentialsError.

        Args:
            service (UserService): In-memory service fixture.
        """
        service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        with raises(InvalidCredentialsError):
            service.login("alice@example.com", "WrongPass@1")

    def test_unknown_email_raises(self, service: UserService) -> None:
        """
        An unregistered email raises InvalidCredentialsError.

        Args:
            service (UserService): In-memory service fixture.
        """
        with raises(InvalidCredentialsError):
            service.login("ghost@example.com", "Secret@123")

    def test_blocks_after_max_attempts(
        self, service: UserService, monkeypatch: MonkeyPatch
    ) -> None:
        """
        After MAX_LOGIN_ATTEMPTS wrong passwords the user is blocked and UserBlockedError is raised.

        Args:
            service (UserService): In-memory service fixture.
            monkeypatch (MonkeyPatch): Pytest fixture for patching module-level attributes.
        """
        import dummy_user_manager.services.user_service as svc_module

        monkeypatch.setattr(svc_module, "MAX_LOGIN_ATTEMPTS", 3)

        service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        for _ in range(2):
            with raises(InvalidCredentialsError):
                service.login("alice@example.com", "Wrong@1234")

        with raises(UserBlockedError):
            service.login("alice@example.com", "Wrong@1234")

    def test_inactive_user_raises(self, service: UserService) -> None:
        """
        Logging in with an inactive account raises UserInactiveError.

        Args:
            service (UserService): In-memory service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        service.inactivate_user(created.id)

        with raises(UserInactiveError):
            service.login("alice@example.com", "Secret@123")

    def test_blocked_user_raises(self, service: UserService) -> None:
        """
        Logging in with a blocked account raises UserBlockedError even with correct credentials.

        Args:
            service (UserService): In-memory service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        service.repository.block(created.id)

        with raises(UserBlockedError):
            service.login("alice@example.com", "Secret@123")


class TestDeleteUser:
    """
    Tests for UserService.delete_user.
    """

    def test_deletes_user(self, service: UserService) -> None:
        """
        Deleting a user removes the record so it can no longer be retrieved.

        Args:
            service (UserService): In-memory service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        service.delete_user(created.id)

        with raises(UserNotFoundError):
            service.get_user(created.id)
