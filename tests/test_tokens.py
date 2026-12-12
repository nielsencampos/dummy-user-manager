"""
Token and Auth Service Tests

Tests for TokenService (JWT access tokens, refresh token rotation and revocation) and
AuthService (login, refresh, logout and the current user check), on an in-memory database
and a movable clock.
"""

from __future__ import annotations

from datetime import timedelta

from duckdb import DuckDBPyConnection
from jwt import encode
from pytest import raises

from dummy_user_manager.core import (
    InvalidCredentialsError,
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
)
from dummy_user_manager.schemas import TokenResponse, UserResponse
from dummy_user_manager.services import AuthService, TokenService, UserService

from .conftest import TEST_SETTINGS, USER_PASSWORD, Clock


class TestAccessToken:
    """
    Tests for signing and checking access tokens.
    """

    def test_round_trip_returns_user_id(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        A fresh access token decodes to its user's ID.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        token: str = token_service.create_access_token(user)

        assert token_service.decode_access_token(token) == user.id

    def test_expired_token_is_rejected(
        self, token_service: TokenService, user: UserResponse, clock: Clock
    ) -> None:
        """
        An access token is rejected once its lifetime has passed.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        token: str = token_service.create_access_token(user)

        clock.advance(minutes=TEST_SETTINGS.access_token_minutes - 1)
        assert token_service.decode_access_token(token) == user.id

        clock.advance(minutes=1)
        with raises(InvalidTokenError):
            token_service.decode_access_token(token)

    def test_tampered_token_is_rejected(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        Changing any character of the signature makes the token invalid.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        token: str = token_service.create_access_token(user)
        tampered: str = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]

        with raises(InvalidTokenError):
            token_service.decode_access_token(tampered)

    def test_token_signed_with_another_key_is_rejected(
        self, token_service: TokenService, user: UserResponse, clock: Clock
    ) -> None:
        """
        A token signed with a different key is rejected, even with valid claims.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        claims: dict[str, object] = {
            "sub": user.id,
            "role": "admin",
            "type": "access",
            "iat": clock(),
            "exp": clock() + timedelta(minutes=5),
        }
        forged: str = encode(claims, "another-key-that-is-long-enough-for-hs256-xx", "HS256")

        with raises(InvalidTokenError):
            token_service.decode_access_token(forged)

    def test_wrong_token_type_is_rejected(
        self, token_service: TokenService, user: UserResponse, clock: Clock
    ) -> None:
        """
        A correctly signed token whose type is not "access" cannot be used as one.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        claims: dict[str, object] = {
            "sub": user.id,
            "type": "refresh",
            "iat": clock(),
            "exp": clock() + timedelta(minutes=5),
        }
        token: str = encode(claims, TEST_SETTINGS.secret_key, "HS256")

        with raises(InvalidTokenError):
            token_service.decode_access_token(token)

    def test_garbage_is_rejected(self, token_service: TokenService) -> None:
        """
        A string that is not a JWT is rejected.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
        """
        with raises(InvalidTokenError):
            token_service.decode_access_token("not-a-token")


class TestRefreshToken:
    """
    Tests for refresh token issue, rotation, reuse detection and revocation.
    """

    def test_issue_pair(self, token_service: TokenService, user: UserResponse) -> None:
        """
        A pair has a usable access token, a refresh token and the access lifetime in seconds.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = token_service.issue_pair(user)

        assert token_service.decode_access_token(pair.access_token) == user.id
        assert pair.refresh_token
        assert pair.token_type == "bearer"
        assert pair.expires_in == TEST_SETTINGS.access_token_minutes * 60

    def test_only_the_hash_is_stored(
        self, token_service: TokenService, user: UserResponse, db: DuckDBPyConnection
    ) -> None:
        """
        The refresh token itself never reaches the database.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            db (DuckDBPyConnection): Active in-memory DuckDB connection fixture.
        """
        pair: TokenResponse = token_service.issue_pair(user)
        stored: list[tuple[str, ...]] = db.execute(
            "SELECT token_hash FROM refresh_tokens"
        ).fetchall()

        assert len(stored) == 1
        assert stored[0][0] != pair.refresh_token

    def test_consume_rotates(self, token_service: TokenService, user: UserResponse) -> None:
        """
        A refresh token works once; the second use fails.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = token_service.issue_pair(user)

        assert token_service.consume_refresh_token(pair.refresh_token) == user.id

        with raises(InvalidTokenError):
            token_service.consume_refresh_token(pair.refresh_token)

    def test_reuse_revokes_every_token_of_the_user(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        Reusing a consumed refresh token revokes the user's other refresh tokens too.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        first: TokenResponse = token_service.issue_pair(user)
        other_session: TokenResponse = token_service.issue_pair(user)

        token_service.consume_refresh_token(first.refresh_token)

        with raises(InvalidTokenError):
            token_service.consume_refresh_token(first.refresh_token)

        with raises(InvalidTokenError):
            token_service.consume_refresh_token(other_session.refresh_token)

    def test_expired_refresh_token_is_rejected(
        self, token_service: TokenService, user: UserResponse, clock: Clock
    ) -> None:
        """
        A refresh token is rejected once its lifetime has passed.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        pair: TokenResponse = token_service.issue_pair(user)

        clock.advance(days=TEST_SETTINGS.refresh_token_days)

        with raises(InvalidTokenError):
            token_service.consume_refresh_token(pair.refresh_token)

    def test_unknown_refresh_token_is_rejected(self, token_service: TokenService) -> None:
        """
        A refresh token that was never issued is rejected.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
        """
        with raises(InvalidTokenError):
            token_service.consume_refresh_token("never-issued")

    def test_revoked_refresh_token_is_rejected(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        A refresh token revoked at logout no longer works.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = token_service.issue_pair(user)

        token_service.revoke_refresh_token(pair.refresh_token)

        with raises(InvalidTokenError):
            token_service.consume_refresh_token(pair.refresh_token)


class TestAuthService:
    """
    Tests for the login, refresh, logout and current user flows.
    """

    def test_login_returns_pair(self, auth_service: AuthService, user: UserResponse) -> None:
        """
        Valid credentials give a pair whose access token belongs to the user.

        Args:
            auth_service (AuthService): Auth service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        assert auth_service.authenticate(pair.access_token).id == user.id

    def test_login_normalizes_email(self, auth_service: AuthService, user: UserResponse) -> None:
        """
        The email typed in the login form is matched case-insensitively.

        Args:
            auth_service (AuthService): Auth service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("  BIA@Example.com ", USER_PASSWORD)

        assert auth_service.authenticate(pair.access_token).id == user.id

    def test_login_wrong_password(self, auth_service: AuthService, user: UserResponse) -> None:
        """
        A wrong password raises InvalidCredentialsError.

        Args:
            auth_service (AuthService): Auth service fixture.
            user (UserResponse): An active user with the user role.
        """
        with raises(InvalidCredentialsError):
            auth_service.login("bia@example.com", "Wrong@1234")

    def test_refresh_gives_new_pair(self, auth_service: AuthService, user: UserResponse) -> None:
        """
        Refreshing returns a different refresh token that works in turn.

        Args:
            auth_service (AuthService): Auth service fixture.
            user (UserResponse): An active user with the user role.
        """
        first: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)
        second: TokenResponse = auth_service.refresh(first.refresh_token)

        assert second.refresh_token != first.refresh_token
        assert auth_service.refresh(second.refresh_token).access_token

    def test_refresh_refused_for_inactive_user(
        self, auth_service: AuthService, service: UserService, user: UserResponse
    ) -> None:
        """
        A refresh token issued before the user was inactivated no longer works.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.repository.inactivate(user.id)  # bypasses the token revocation on purpose

        with raises(UserInactiveError):
            auth_service.refresh(pair.refresh_token)

    def test_logout_revokes(self, auth_service: AuthService, user: UserResponse) -> None:
        """
        After logout, the refresh token cannot be used.

        Args:
            auth_service (AuthService): Auth service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        auth_service.logout(pair.refresh_token)

        with raises(InvalidTokenError):
            auth_service.refresh(pair.refresh_token)

    def test_logout_with_unknown_token_is_silent(self, auth_service: AuthService) -> None:
        """
        Logging out with an unknown token does not raise.

        Args:
            auth_service (AuthService): Auth service fixture.
        """
        auth_service.logout("never-issued")

    def test_authenticate_deleted_user(
        self, auth_service: AuthService, service: UserService, user: UserResponse
    ) -> None:
        """
        An access token of a deleted user is rejected as invalid.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.delete_user(user.id)

        with raises(InvalidTokenError):
            auth_service.authenticate(pair.access_token)

    def test_authenticate_blocked_user(
        self, auth_service: AuthService, service: UserService, user: UserResponse
    ) -> None:
        """
        An access token of a user blocked after login is refused at once.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): In-memory user service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.repository.block(user.id)

        with raises(UserBlockedError):
            auth_service.authenticate(pair.access_token)
