"""
Token and Auth Service Tests

Tests for TokenService (JWT access tokens, refresh token rotation and revocation) and
AuthService (login, refresh, logout and the current user check), on the test PostgreSQL and a
movable clock.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from hashlib import sha256
from threading import Barrier, Thread
from typing import Any, Final

from jwt import encode
from psycopg import Connection
from pytest import raises

from dummy_user_manager.core import (
    InvalidCredentialsError,
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
)
from dummy_user_manager.repositories import RefreshTokenRepository
from dummy_user_manager.schemas import TokenResponse, UserResponse
from dummy_user_manager.services import AuthService, TokenService, UserService

from .conftest import TEST_SETTINGS, USER_PASSWORD, Clock, open_connection

RACE_ROUNDS: Final[int] = 50
RACERS: Final[int] = 4


class InterleavingRepository(RefreshTokenRepository):
    """
    A token repository that runs a callback right after its first read or consume, to put a
    second request between the first request's check and its revocation.
    """

    def __init__(self, connection: Connection[Any]) -> None:
        """
        Initialize InterleavingRepository with no callback set.

        Args:
            connection (Connection[Any]): An active psycopg connection.
        """
        super().__init__(connection)
        self.between: Callable[[], None] | None = None

    def _run_between(self) -> None:
        """
        Run the callback once, then forget it.
        """
        callback: Callable[[], None] | None = self.between
        self.between = None

        if callback is not None:
            callback()

    def get(self, token_hash: str) -> dict[str, Any] | None:
        """
        Read the token, then let the other request run.

        Args:
            token_hash (str): SHA-256 hex digest of the token.

        Returns:
            dict[str, Any] | None: The stored token, as RefreshTokenRepository.get returns it.
        """
        stored: dict[str, Any] | None = super().get(token_hash)

        self._run_between()

        return stored

    def consume(self, token_hash: str, now: datetime) -> str | None:
        """
        Consume the token, then let the other request run.

        Args:
            token_hash (str): SHA-256 hex digest of the token.
            now (datetime): The revocation time (UTC).

        Returns:
            str | None: The user ID, as RefreshTokenRepository.consume returns it.
        """
        user_id: str | None = super().consume(token_hash, now)

        self._run_between()

        return user_id


def race(racers: list[TokenService], token: str, user: UserResponse) -> tuple[list[str], list[str]]:
    """
    Refresh with the same token from each service at the same moment, one thread per service.

    Args:
        racers (list[TokenService]): The services, each on its own connection.
        token (str): The refresh token every thread uses.
        user (UserResponse): The token's user, what load_user returns.

    Returns:
        tuple[list[str], list[str]]: One outcome per thread ("ok", "rejected", or the name of any
            other error), and the refresh tokens the winners got.
    """
    start: Barrier = Barrier(len(racers))
    outcomes: list[str] = []
    successors: list[str] = []

    def use(racer: TokenService) -> None:
        """
        Wait for the other threads, then use the token.

        Args:
            racer (TokenService): This thread's service.
        """
        start.wait()

        try:
            pair: TokenResponse = racer.rotate_refresh_token(token, lambda _: user)
            successors.append(pair.refresh_token)
            outcomes.append("ok")
        except InvalidTokenError:
            outcomes.append("rejected")
        except Exception as exception:  # noqa: BLE001 - any other error fails the test
            outcomes.append(type(exception).__name__)

    threads: list[Thread] = [Thread(target=use, args=(racer,)) for racer in racers]

    for thread in threads:
        thread.start()

    for thread in threads:
        thread.join()

    return outcomes, successors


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
        self, token_service: TokenService, user: UserResponse, db: Connection[Any]
    ) -> None:
        """
        The refresh token itself never reaches the database.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            db (Connection[Any]): The test database connection fixture.
        """
        pair: TokenResponse = token_service.issue_pair(user)
        stored: list[tuple[Any, ...]] = db.execute(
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

    def test_interleaved_second_use_is_reuse(
        self, db: Connection[Any], user: UserResponse, clock: Clock
    ) -> None:
        """
        A second request that runs between the first one's check and its revocation is treated
        as reuse: exactly one request gets the user back, and the other revokes every token.

        Args:
            db (Connection[Any]): The test database connection fixture.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        first: TokenService = TokenService(TEST_SETTINGS, InterleavingRepository(db), clock)
        second: TokenService = TokenService(TEST_SETTINGS, RefreshTokenRepository(db), clock)
        pair: TokenResponse = first.issue_pair(user)
        other_session: TokenResponse = first.issue_pair(user)
        outcomes: list[str] = []

        def second_request() -> None:
            """
            Use the same refresh token from the second service.
            """
            try:
                second.consume_refresh_token(pair.refresh_token)
                outcomes.append("ok")
            except InvalidTokenError:
                outcomes.append("rejected")

        assert isinstance(first.repository, InterleavingRepository)
        first.repository.between = second_request

        try:
            first.consume_refresh_token(pair.refresh_token)
            outcomes.append("ok")
        except InvalidTokenError:
            outcomes.append("rejected")

        assert sorted(outcomes) == ["ok", "rejected"]

        with raises(InvalidTokenError):
            second.consume_refresh_token(other_session.refresh_token)

    def test_concurrent_refreshes_only_one_wins(
        self, database_url: str, user: UserResponse
    ) -> None:
        """
        Several threads, each with its own connection, refresh with the same token at the same
        time: one gets a new pair, the others are rejected without a database error, and the
        winner's new refresh token ends up revoked, since the others' reuse revokes every token
        of the user only after the winner's rotation committed. Round after round.

        Args:
            database_url (str): The session's database URL, for one connection per thread.
            user (UserResponse): An active user with the user role.
        """
        connections: list[Connection[Any]] = [
            open_connection(database_url) for _ in range(RACERS + 1)
        ]

        try:
            issuer: TokenService = TokenService(
                TEST_SETTINGS, RefreshTokenRepository(connections[0])
            )
            racers: list[TokenService] = [
                TokenService(TEST_SETTINGS, RefreshTokenRepository(connection))
                for connection in connections[1:]
            ]

            for _ in range(RACE_ROUNDS):
                token: str = issuer.issue_pair(user).refresh_token
                outcomes: list[str]
                successors: list[str]

                outcomes, successors = race(racers, token, user)

                assert sorted(outcomes) == ["ok"] + ["rejected"] * (RACERS - 1)

                with raises(InvalidTokenError):
                    issuer.consume_refresh_token(successors[0])
        finally:
            for connection in connections:
                connection.close()

    def test_reuse_during_rotation_revokes_the_successor(
        self, db: Connection[Any], database_url: str, user: UserResponse, clock: Clock
    ) -> None:
        """
        A reuse of the token that lands while its rotation is still open (consumed, successor
        not stored yet) waits for the rotation to commit, then revokes the successor too.

        Without the rotation's transaction and the lock on the user's row, the reuse would
        revoke every token before the successor exists, and a stolen token would leave a live
        one behind.

        Args:
            db (Connection[Any]): The test database connection fixture (the winner's).
            database_url (str): The session's database URL, for the reuser's connection.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        winner: TokenService = TokenService(TEST_SETTINGS, InterleavingRepository(db), clock)
        pair: TokenResponse = winner.issue_pair(user)
        reuser_connection: Connection[Any] = open_connection(database_url)
        reuser: TokenService = TokenService(
            TEST_SETTINGS, RefreshTokenRepository(reuser_connection), clock
        )
        outcomes: list[str] = []

        def reuse() -> None:
            """
            Send the same token from another connection.
            """
            try:
                reuser.consume_refresh_token(pair.refresh_token)
                outcomes.append("ok")
            except InvalidTokenError:
                outcomes.append("rejected")

        reuse_thread: Thread = Thread(target=reuse)

        def start_reuse() -> None:
            """
            Start the reuse, and give it time to finish if nothing holds it back.
            """
            reuse_thread.start()
            reuse_thread.join(0.5)

        assert isinstance(winner.repository, InterleavingRepository)
        winner.repository.between = start_reuse

        try:
            successor: TokenResponse = winner.rotate_refresh_token(
                pair.refresh_token, lambda _: user
            )
            reuse_thread.join()
        finally:
            reuser_connection.close()

        assert outcomes == ["rejected"]

        with raises(InvalidTokenError):
            winner.consume_refresh_token(successor.refresh_token)

    def test_refused_user_keeps_the_token_revoked(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        When load_user refuses the user, no pair is issued and the consumed token stays revoked
        (the refusal is raised after the commit, not inside the transaction).

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = token_service.issue_pair(user)

        def refuse(user_id: str) -> UserResponse:
            """
            Refuse every user, as a blocked one would be.

            Args:
                user_id (str): The token's user.

            Returns:
                UserResponse: Never.

            Raises:
                UserBlockedError: Always.
            """
            raise UserBlockedError(user_id)

        with raises(UserBlockedError):
            token_service.rotate_refresh_token(pair.refresh_token, refuse)

        stored: dict[str, Any] | None = token_service.repository.get(
            sha256(pair.refresh_token.encode()).hexdigest()
        )

        assert stored is not None
        assert stored["revoked_at"] is not None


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
            service (UserService): User service fixture.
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
            service (UserService): User service fixture.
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
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("bia@example.com", USER_PASSWORD)

        service.repository.block(user.id)

        with raises(UserBlockedError):
            auth_service.authenticate(pair.access_token)
