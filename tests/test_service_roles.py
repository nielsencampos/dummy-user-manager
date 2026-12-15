"""
User Service Role Tests

Tests for the v2 rules of UserService: roles, the first admin, the last admin protection,
profile and password changes, and the refresh tokens revoked along the way.
"""

from __future__ import annotations

from threading import Thread
from typing import Any

from psycopg import Connection, OperationalError
from pytest import MonkeyPatch, mark, raises

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    IncorrectPasswordError,
    InvalidTokenError,
    LastAdminError,
)
from dummy_user_manager.db import Database
from dummy_user_manager.repositories import InviteRepository, RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import (
    PasswordChange,
    ProfileUpdate,
    Role,
    TokenResponse,
    UserCreate,
    UserResponse,
    UserUpdate,
)
from dummy_user_manager.services import AuthService, TokenService, UserService

from .conftest import ADMIN_PASSWORD, USER_PASSWORD, database_on, open_connection, same


class TestRoles:
    """
    Tests for the role on create, update and in the first admin.
    """

    def test_role_defaults_to_user(self, service: UserService) -> None:
        """
        A user created without a role gets the user role.

        Args:
            service (UserService): User service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        assert created.role == Role.USER

    def test_create_admin_forces_admin_role(self, service: UserService) -> None:
        """
        create_admin makes an admin even when the payload says user.

        Args:
            service (UserService): User service fixture.
        """
        created: UserResponse = service.create_admin(
            UserCreate(
                name="Ana Admin", email="ana@example.com", password=ADMIN_PASSWORD, role=Role.USER
            )
        )

        assert created.role == Role.ADMIN

    def test_has_admin(self, service: UserService, user: UserResponse) -> None:
        """
        has_admin is False with only regular users and True once an admin exists.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        assert service.has_admin() is False

        service.create_admin(
            UserCreate(name="Ana Admin", email="ana@example.com", password=ADMIN_PASSWORD)
        )

        assert service.has_admin() is True

    def test_promote_user(self, service: UserService, user: UserResponse) -> None:
        """
        An admin can promote a user to admin.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        updated: UserResponse = service.update_user(user.id, UserUpdate(role=Role.ADMIN))

        assert updated.role == Role.ADMIN


class TestLastAdmin:
    """
    Tests for the protection of the last usable admin.
    """

    def test_cannot_inactivate_last_admin(self, service: UserService, admin: UserResponse) -> None:
        """
        Inactivating the only active admin is refused.

        Args:
            service (UserService): User service fixture.
            admin (UserResponse): An active admin.
        """
        with raises(LastAdminError):
            service.inactivate_user(admin.id)

    def test_cannot_delete_last_admin(self, service: UserService, admin: UserResponse) -> None:
        """
        Deleting the only active admin is refused.

        Args:
            service (UserService): User service fixture.
            admin (UserResponse): An active admin.
        """
        with raises(LastAdminError):
            service.delete_user(admin.id)

    def test_cannot_demote_last_admin(self, service: UserService, admin: UserResponse) -> None:
        """
        Changing the only active admin's role to user is refused.

        Args:
            service (UserService): User service fixture.
            admin (UserResponse): An active admin.
        """
        with raises(LastAdminError):
            service.update_user(admin.id, UserUpdate(role=Role.USER))

    def test_can_inactivate_an_admin_when_another_exists(
        self, service: UserService, admin: UserResponse
    ) -> None:
        """
        With two active admins, one of them can be inactivated.

        Args:
            service (UserService): User service fixture.
            admin (UserResponse): An active admin.
        """
        service.create_admin(
            UserCreate(name="Caio Admin", email="caio@example.com", password=ADMIN_PASSWORD)
        )

        assert service.inactivate_user(admin.id).is_active is False

    def test_two_admins_removed_at_once_leave_one(
        self, service: UserService, admin: UserResponse, database_url: str
    ) -> None:
        """
        While one request is inactivating an admin (active admins locked, not yet committed),
        another request inactivating the other admin waits, then sees only one admin left and is
        refused: two replicas can never leave the system without an admin.

        Args:
            service (UserService): User service fixture (the first request's).
            admin (UserResponse): An active admin.
            database_url (str): The session's database URL, for the second request.
        """
        other: UserResponse = service.create_admin(
            UserCreate(name="Otto Admin", email="otto@example.com", password=ADMIN_PASSWORD)
        )
        connection: Connection[Any] = open_connection(database_url)
        database: Database = database_on(connection)
        second: UserService = UserService(
            UserRepository(database),
            RefreshTokenRepository(database),
            InviteRepository(database),
        )
        outcomes: list[str] = []

        def inactivate_other() -> None:
            """
            Inactivate the other admin from the second request.
            """
            try:
                second.inactivate_user(other.id)
                outcomes.append("ok")
            except LastAdminError:
                outcomes.append("refused")

        thread: Thread = Thread(target=inactivate_other)

        try:
            with service.repository.transaction():
                assert service.repository.lock_active_admins() == {admin.id, other.id}

                service.repository.inactivate(admin.id)
                thread.start()
                thread.join(0.5)

                assert thread.is_alive()  # waiting for the first request's locks

            thread.join()
        finally:
            connection.close()

        assert outcomes == ["refused"]
        assert service.get_user(other.id).is_active

    def test_same_role_update_is_allowed(self, service: UserService, admin: UserResponse) -> None:
        """
        Sending the admin's current role is not a demotion.

        Args:
            service (UserService): User service fixture.
            admin (UserResponse): An active admin.
        """
        assert service.update_user(admin.id, UserUpdate(role=Role.ADMIN)).role == Role.ADMIN


class TestProfileAndPassword:
    """
    Tests for a user changing their own profile and password.
    """

    def test_update_profile(self, service: UserService, user: UserResponse) -> None:
        """
        A user can change their name and email.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        updated: UserResponse = service.update_profile(
            user.id, ProfileUpdate(name="Bia Lima", email="bia.lima@example.com")
        )

        assert (updated.name, updated.email) == ("Bia Lima", "bia.lima@example.com")
        assert updated.role == Role.USER

    def test_update_profile_duplicate_email(
        self, service: UserService, user: UserResponse, admin: UserResponse
    ) -> None:
        """
        Taking another user's email raises EmailAlreadyExistsError.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
            admin (UserResponse): An active admin.
        """
        with raises(EmailAlreadyExistsError):
            service.update_profile(user.id, ProfileUpdate(email="admin@example.com"))

    def test_change_password(self, service: UserService, user: UserResponse) -> None:
        """
        After a password change, only the new password logs in.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        service.change_password(
            user.id, PasswordChange(current_password=USER_PASSWORD, new_password="Novo@12345")
        )

        assert service.login("bia@example.com", "Novo@12345", same).id == user.id

    def test_change_password_wrong_current(self, service: UserService, user: UserResponse) -> None:
        """
        A wrong current password raises IncorrectPasswordError and keeps the old password.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        with raises(IncorrectPasswordError):
            service.change_password(
                user.id, PasswordChange(current_password="Wrong@1234", new_password="Novo@12345")
            )

        assert service.login("bia@example.com", USER_PASSWORD, same).id == user.id

    def test_change_password_overlong_current(
        self, service: UserService, user: UserResponse
    ) -> None:
        """
        A current password longer than bcrypt's 72 bytes is just wrong: IncorrectPasswordError, not
        a crash.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        with raises(IncorrectPasswordError):
            service.change_password(
                user.id, PasswordChange(current_password="A" * 100, new_password="Novo@12345")
            )


class TestTokenRevocation:
    """
    Tests for the refresh tokens revoked when a user loses access or changes password.
    """

    def test_password_change_revokes_refresh_tokens(
        self, auth_service: AuthService, service: UserService, user: UserResponse
    ) -> None:
        """
        Changing one's own password logs out every session.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.change_password(
            user.id, PasswordChange(current_password=USER_PASSWORD, new_password="Novo@12345")
        )

        with raises(InvalidTokenError):
            auth_service.refresh(pair.refresh_token)

    def test_admin_password_reset_revokes_refresh_tokens(
        self, auth_service: AuthService, service: UserService, user: UserResponse
    ) -> None:
        """
        An admin setting a user's password logs that user out.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.update_user(user.id, UserUpdate(password="Novo@12345"))

        with raises(InvalidTokenError):
            auth_service.refresh(pair.refresh_token)

    def test_inactivate_revokes_refresh_tokens(
        self, auth_service: AuthService, service: UserService, user: UserResponse
    ) -> None:
        """
        Inactivating a user revokes their refresh tokens, so reactivation does not revive them.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.inactivate_user(user.id)
        service.reactivate_user(user.id)

        with raises(InvalidTokenError):
            auth_service.refresh(pair.refresh_token)

    @mark.parametrize("action", ["change_password", "update_user", "inactivate_user"])
    def test_revocation_and_change_are_one_transaction(
        self, service: UserService, user: UserResponse, monkeypatch: MonkeyPatch, action: str
    ) -> None:
        """
        If the tokens cannot be revoked, the change that calls for it is not saved either: a new
        password (or an inactive user) never coexists with sessions that should be gone.

        Args:
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            action (str): The service method that revokes the tokens.
        """
        before: dict[str, Any] = service.repository.get_by_id(user.id)
        arguments: dict[str, list[Any]] = {
            "change_password": [
                PasswordChange(current_password=USER_PASSWORD, new_password="Novo@12345")
            ],
            "update_user": [UserUpdate(password="Novo@12345")],
            "inactivate_user": [],
        }

        def failing_revoke(*_: Any) -> None:
            """
            Fail as a lost connection would.

            Args:
                *_ (Any): Ignored.

            Raises:
                OperationalError: Always.
            """
            raise OperationalError("connection lost")

        monkeypatch.setattr(service.tokens, "revoke_all_for_user", failing_revoke)

        with raises(OperationalError):
            getattr(service, action)(user.id, *arguments[action])

        assert service.repository.get_by_id(user.id) == before

    def test_delete_removes_refresh_tokens(
        self,
        db: Connection[Any],
        token_service: TokenService,
        service: UserService,
        user: UserResponse,
    ) -> None:
        """
        Deleting a user deletes their refresh tokens (the foreign key cascades).

        Args:
            db (Connection[Any]): The test database connection fixture.
            token_service (TokenService): Token service fixture with the movable clock.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        token_service.issue_pair(user)
        token_service.issue_pair(user)

        service.delete_user(user.id)

        assert db.execute("SELECT COUNT(1) FROM refresh_tokens").fetchone() == (0,)
