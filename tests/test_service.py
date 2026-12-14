"""
User Service Tests

Tests for UserService business logic using an in-memory DuckDB instance.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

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

    def test_password_over_72_bytes_counts_as_wrong(self, service: UserService) -> None:
        """
        A login password longer than bcrypt's 72 bytes is a wrong password (counted toward the
        lockout), not an error.

        Args:
            service (UserService): In-memory service fixture.
        """
        service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        with raises(InvalidCredentialsError):
            service.login("alice@example.com", "A" * 100)

        assert service.repository.get_by_email("alice@example.com")["failed_login_attempts"] == 1

    def test_unknown_email_costs_one_bcrypt_check(
        self, service: UserService, monkeypatch: MonkeyPatch
    ) -> None:
        """
        An unknown email and a blocked user run one bcrypt check each, like a wrong password, so the
        response time does not reveal which emails exist or their state.

        Args:
            service (UserService): In-memory service fixture.
            monkeypatch (MonkeyPatch): Pytest fixture for patching module-level attributes.
        """
        import dummy_user_manager.services.user_service as svc_module

        service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        calls: list[bytes] = []
        real_checkpw: Callable[[bytes, bytes], bool] = svc_module.checkpw

        def counting_checkpw(password: bytes, hashed: bytes) -> bool:
            """
            Record the call and run the real check.

            Args:
                password (bytes): The password.
                hashed (bytes): The bcrypt hash.

            Returns:
                bool: The real result.
            """
            calls.append(hashed)

            return real_checkpw(password, hashed)

        monkeypatch.setattr(svc_module, "checkpw", counting_checkpw)

        blocked: UserResponse = service.create_user(
            UserCreate(name="Bruno Lima", email="bruno@example.com", password="Secret@123")
        )
        service.repository.block(blocked.id)

        for email in ("ghost@example.com", "alice@example.com", "bruno@example.com"):
            with raises(InvalidCredentialsError):
                service.login(email, "Wrong@1234")

        assert len(calls) == 3

    def test_blocks_after_max_attempts(
        self, service: UserService, monkeypatch: MonkeyPatch
    ) -> None:
        """
        After MAX_LOGIN_ATTEMPTS wrong passwords the user is blocked. The attempt that blocks still
        gets InvalidCredentialsError; the right password then gets UserBlockedError.

        Args:
            service (UserService): In-memory service fixture.
            monkeypatch (MonkeyPatch): Pytest fixture for patching module-level attributes.
        """
        import dummy_user_manager.services.user_service as svc_module

        monkeypatch.setattr(svc_module, "MAX_LOGIN_ATTEMPTS", 3)

        service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        for _ in range(3):
            with raises(InvalidCredentialsError):
                service.login("alice@example.com", "Wrong@1234")

        assert service.repository.get_by_email("alice@example.com")["is_blocked"] is True

        with raises(UserBlockedError):
            service.login("alice@example.com", "Secret@123")

    def test_wrong_password_on_blocked_or_inactive_user(self, service: UserService) -> None:
        """
        A wrong password gets InvalidCredentialsError for a blocked and for an inactive user, as for
        an unknown email, and leaves their state unchanged.

        Args:
            service (UserService): In-memory service fixture.
        """
        blocked: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )
        inactive: UserResponse = service.create_user(
            UserCreate(name="Bruno Lima", email="bruno@example.com", password="Secret@123")
        )
        service.repository.block(blocked.id)
        service.inactivate_user(inactive.id)

        for email in ("alice@example.com", "bruno@example.com"):
            with raises(InvalidCredentialsError):
                service.login(email, "Wrong@1234")

            stored: dict[str, Any] = service.repository.get_by_email(email)

            assert stored["failed_login_attempts"] == 0

        assert service.repository.get_by_email("alice@example.com")["is_blocked"] is True
        assert service.repository.get_by_email("bruno@example.com")["is_active"] is False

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
