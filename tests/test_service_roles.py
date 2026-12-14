"""
User Service Role Tests

Tests for the v2 rules of UserService: roles, the first admin, the last admin protection,
profile and password changes, and the refresh tokens revoked along the way.
"""

from __future__ import annotations

from pytest import raises

from dummy_user_manager.core import (
    EmailAlreadyExistsError,
    IncorrectPasswordError,
    InvalidTokenError,
    LastAdminError,
)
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

from .conftest import ADMIN_PASSWORD, USER_PASSWORD


class TestRoles:
    """
    Tests for the role on create, update and in the first admin.
    """

    def test_role_defaults_to_user(self, service: UserService) -> None:
        """
        A user created without a role gets the user role.

        Args:
            service (UserService): In-memory user service fixture.
        """
        created: UserResponse = service.create_user(
            UserCreate(name="Alice Silva", email="alice@example.com", password="Secret@123")
        )

        assert created.role == Role.USER

    def test_create_admin_forces_admin_role(self, service: UserService) -> None:
        """
        create_admin makes an admin even when the payload says user.

        Args:
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        updated: UserResponse = service.update_user(user.id, UserUpdate(role=Role.ADMIN))

        assert updated.role == Role.ADMIN


class TestLastAdmin:
    """
    Tests for the protection of the last active admin.
    """

    def test_cannot_inactivate_last_admin(self, service: UserService, admin: UserResponse) -> None:
        """
        Inactivating the only active admin is refused.

        Args:
            service (UserService): In-memory user service fixture.
            admin (UserResponse): An active admin.
        """
        with raises(LastAdminError):
            service.inactivate_user(admin.id)

    def test_cannot_delete_last_admin(self, service: UserService, admin: UserResponse) -> None:
        """
        Deleting the only active admin is refused.

        Args:
            service (UserService): In-memory user service fixture.
            admin (UserResponse): An active admin.
        """
        with raises(LastAdminError):
            service.delete_user(admin.id)

    def test_cannot_demote_last_admin(self, service: UserService, admin: UserResponse) -> None:
        """
        Changing the only active admin's role to user is refused.

        Args:
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
            admin (UserResponse): An active admin.
        """
        service.create_admin(
            UserCreate(name="Caio Admin", email="caio@example.com", password=ADMIN_PASSWORD)
        )

        assert service.inactivate_user(admin.id).is_active is False

    def test_same_role_update_is_allowed(self, service: UserService, admin: UserResponse) -> None:
        """
        Sending the admin's current role is not a demotion.

        Args:
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
            admin (UserResponse): An active admin.
        """
        with raises(EmailAlreadyExistsError):
            service.update_profile(user.id, ProfileUpdate(email="admin@example.com"))

    def test_change_password(self, service: UserService, user: UserResponse) -> None:
        """
        After a password change, only the new password logs in.

        Args:
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        service.change_password(
            user.id, PasswordChange(current_password=USER_PASSWORD, new_password="Novo@12345")
        )

        assert service.login("bia@example.com", "Novo@12345").id == user.id

    def test_change_password_wrong_current(self, service: UserService, user: UserResponse) -> None:
        """
        A wrong current password raises IncorrectPasswordError and keeps the old password.

        Args:
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        with raises(IncorrectPasswordError):
            service.change_password(
                user.id, PasswordChange(current_password="Wrong@1234", new_password="Novo@12345")
            )

        assert service.login("bia@example.com", USER_PASSWORD).id == user.id

    def test_change_password_overlong_current(
        self, service: UserService, user: UserResponse
    ) -> None:
        """
        A current password longer than bcrypt's 72 bytes is just wrong: IncorrectPasswordError, not
        a crash.

        Args:
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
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
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.inactivate_user(user.id)
        service.reactivate_user(user.id)

        with raises(InvalidTokenError):
            auth_service.refresh(pair.refresh_token)

    def test_delete_removes_refresh_tokens(
        self, token_service: TokenService, service: UserService, user: UserResponse
    ) -> None:
        """
        Deleting a user deletes their refresh tokens.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        token_service.issue_pair(user)
        token_service.issue_pair(user)

        service.delete_user(user.id)

        assert service.tokens.connection.execute(
            "SELECT COUNT(1) FROM refresh_tokens"
        ).fetchone() == (0,)
