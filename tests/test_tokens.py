"""
Token and Auth Service Tests

Tests for TokenService (JWT access tokens, refresh token rotation and revocation) and
AuthService (login, refresh, logout and the current user check), on the test database and a
movable clock.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from threading import Barrier, Thread
from typing import Any, Final

from jwt import encode
from loguru import logger
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.core import (
    InvalidCredentialsError,
    InvalidTokenError,
    UserBlockedError,
    UserInactiveError,
)
from dummy_user_manager.db import Connection, Database
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import TokenResponse, UserResponse
from dummy_user_manager.services import AuthService, TokenService, UserService
from dummy_user_manager.services.token_service import hash_token

from .conftest import TEST_SETTINGS, USER_PASSWORD, Clock, database_on, open_connection
from .test_concurrency import Attempt

REUSE_WARNING: Final[str] = "Revoked refresh token reused"
RACE_ROUNDS: Final[int] = 50
RACERS: Final[int] = 4


@fixture
def warnings() -> Iterator[list[str]]:
    """
    Collect the warnings logged during the test.

    Yields:
        list[str]: The message of each warning, in order.
    """
    messages: list[str] = []
    sink: int = logger.add(messages.append, level="WARNING", format="{message}")

    yield messages

    logger.remove(sink)


def reuses(warnings: list[str]) -> int:
    """
    Count the warnings of a reused refresh token.

    Args:
        warnings (list[str]): The warnings, from the fixture.

    Returns:
        int: How many there are.
    """
    return sum(REUSE_WARNING in message for message in warnings)


class InterleavingRepository(RefreshTokenRepository):
    """
    A token repository that runs a callback right after its first read or consume, to put a
    second request between the first request's check and its revocation.
    """

    def __init__(self, database: Database) -> None:
        """
        Initialize InterleavingRepository with no callback set.

        Args:
            database (Database): Lends the connections.
        """
        super().__init__(database)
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


def refresh(service: TokenService, token: str, user: UserResponse) -> TokenResponse:
    """
    Rotate a refresh token, with its user always allowed.

    Args:
        service (TokenService): The service.
        token (str): The refresh token.
        user (UserResponse): The token's user, what load_user returns.

    Returns:
        TokenResponse: The next pair.
    """
    return service.rotate_refresh_token(token, lambda _: user)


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
        self, token_service: TokenService, user: UserResponse, db: Connection
    ) -> None:
        """
        The refresh token itself never reaches the database.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            db (Connection): The test database connection fixture.
        """
        pair: TokenResponse = token_service.issue_pair(user)
        stored: list[tuple[Any, ...]] = db.execute(
            "SELECT token_hash FROM refresh_tokens"
        ).fetchall()

        assert len(stored) == 1
        assert stored[0][0] != pair.refresh_token

    def test_refresh_token_works_once(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        A refresh token works once; the second use fails.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = token_service.issue_pair(user)

        assert refresh(token_service, pair.refresh_token, user).refresh_token

        with raises(InvalidTokenError):
            refresh(token_service, pair.refresh_token, user)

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

        refresh(token_service, first.refresh_token, user)

        with raises(InvalidTokenError):
            refresh(token_service, first.refresh_token, user)

        with raises(InvalidTokenError):
            refresh(token_service, other_session.refresh_token, user)

    def test_copy_ends_the_sessions_only_once(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        After a reuse was noticed, the same copies sent again do nothing to a new login: without
        this, whoever has one would end every session until it expires.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        stolen: TokenResponse = token_service.issue_pair(user)
        successor: TokenResponse = refresh(token_service, stolen.refresh_token, user)

        with raises(InvalidTokenError):
            refresh(token_service, stolen.refresh_token, user)

        later: TokenResponse = token_service.issue_pair(user)

        for pair in (stolen, successor):
            with raises(InvalidTokenError):
                refresh(token_service, pair.refresh_token, user)

        assert refresh(token_service, later.refresh_token, user).refresh_token

    def test_logout_with_an_exchanged_token_is_a_reuse(
        self, db: Connection, token_service: TokenService, user: UserResponse, warnings: list[str]
    ) -> None:
        """
        A logout with a token that was already exchanged is a reuse: the device that logs out had
        a copy that somebody else exchanged. Every token of the user is deleted, once, with the
        warning of a reuse. Leaving it alone would let a thief who exchanged a copy keep the new
        token, with nobody noticing.

        Args:
            db (Connection): The test database connection fixture.
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            warnings (list[str]): The warnings logged.
        """
        stolen: TokenResponse = token_service.issue_pair(user)
        other: TokenResponse = token_service.issue_pair(user)
        successor: TokenResponse = refresh(token_service, stolen.refresh_token, user)

        token_service.revoke_refresh_token(stolen.refresh_token)
        token_service.revoke_refresh_token(stolen.refresh_token)  # gone now: no second warning

        for pair in (successor, other, stolen):
            with raises(InvalidTokenError):
                refresh(token_service, pair.refresh_token, user)

        assert reuses(warnings) == 1
        assert db.execute("SELECT COUNT(1) FROM refresh_tokens").fetchone() == (0,)
        assert refresh(token_service, token_service.issue_pair(user).refresh_token, user)

    @mark.parametrize("exchanged", [False, True])
    def test_logout_with_an_expired_token(
        self,
        token_service: TokenService,
        user: UserResponse,
        clock: Clock,
        warnings: list[str],
        exchanged: bool,
    ) -> None:
        """
        A logout with an expired token deletes it alone, as it does a live one: it was never
        exchanged, so it is no reuse. One that was exchanged, and expired since, is still a reuse,
        as at a refresh.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
            warnings (list[str]): The warnings logged.
            exchanged (bool): Whether a refresh exchanged the token before it expired.
        """
        expired: str = token_service.issue_pair(user).refresh_token

        if exchanged:
            refresh(token_service, expired, user)

        clock.advance(days=TEST_SETTINGS.refresh_token_days - 3)
        other: str = token_service.issue_pair(user).refresh_token
        clock.advance(days=4)

        token_service.revoke_refresh_token(expired)

        if exchanged:
            with raises(InvalidTokenError):
                refresh(token_service, other, user)
        else:
            assert refresh(token_service, other, user)

        assert reuses(warnings) == (1 if exchanged else 0)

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
            refresh(token_service, pair.refresh_token, user)

    def test_unknown_refresh_token_is_rejected(
        self, token_service: TokenService, user: UserResponse
    ) -> None:
        """
        A refresh token that was never issued is rejected.

        Args:
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
        """
        with raises(InvalidTokenError):
            refresh(token_service, "never-issued", user)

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
            refresh(token_service, pair.refresh_token, user)

    def test_interleaved_second_use_is_reuse(
        self, db: Connection, user: UserResponse, clock: Clock
    ) -> None:
        """
        A second request that runs between the first one's check and its revocation is treated
        as reuse: exactly one request gets the user back, and the other revokes every token.

        Args:
            db (Connection): The test database connection fixture.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        first: TokenService = TokenService(
            TEST_SETTINGS, InterleavingRepository(database_on(db)), clock
        )
        second: TokenService = TokenService(
            TEST_SETTINGS, RefreshTokenRepository(database_on(db)), clock
        )
        pair: TokenResponse = first.issue_pair(user)
        other_session: TokenResponse = first.issue_pair(user)
        outcomes: list[str] = []

        def second_request() -> None:
            """
            Use the same refresh token from the second service.
            """
            try:
                refresh(second, pair.refresh_token, user)
                outcomes.append("ok")
            except InvalidTokenError:
                outcomes.append("rejected")

        assert isinstance(first.repository, InterleavingRepository)
        first.repository.between = second_request

        try:
            refresh(first, pair.refresh_token, user)
            outcomes.append("ok")
        except InvalidTokenError:
            outcomes.append("rejected")

        assert sorted(outcomes) == ["ok", "rejected"]

        with raises(InvalidTokenError):
            refresh(second, other_session.refresh_token, user)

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
        connections: list[Connection] = [open_connection(database_url) for _ in range(RACERS + 1)]

        try:
            issuer: TokenService = TokenService(
                TEST_SETTINGS, RefreshTokenRepository(database_on(connections[0]))
            )
            racers: list[TokenService] = [
                TokenService(TEST_SETTINGS, RefreshTokenRepository(database_on(connection)))
                for connection in connections[1:]
            ]

            for _ in range(RACE_ROUNDS):
                token: str = issuer.issue_pair(user).refresh_token
                outcomes: list[str]
                successors: list[str]

                outcomes, successors = race(racers, token, user)

                assert sorted(outcomes) == ["ok"] + ["rejected"] * (RACERS - 1)

                with raises(InvalidTokenError):
                    refresh(issuer, successors[0], user)
        finally:
            for connection in connections:
                connection.close()

    def test_reuse_during_rotation_revokes_the_successor(
        self, db: Connection, database_url: str, user: UserResponse, clock: Clock
    ) -> None:
        """
        A reuse of the token that lands while its rotation is still open (consumed, successor
        not stored yet) waits for the rotation to commit, then revokes the successor too.

        Without the rotation's transaction and the lock on the user's row, the reuse would
        revoke every token before the successor exists, and a stolen token would leave a live
        one behind.

        Args:
            db (Connection): The test database connection fixture (the winner's).
            database_url (str): The session's database URL, for the reuser's connection.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        winner: TokenService = TokenService(
            TEST_SETTINGS, InterleavingRepository(database_on(db)), clock
        )
        pair: TokenResponse = winner.issue_pair(user)
        reuser_connection: Connection = open_connection(database_url)
        reuser: TokenService = TokenService(
            TEST_SETTINGS, RefreshTokenRepository(database_on(reuser_connection)), clock
        )
        outcomes: list[str] = []

        def reuse() -> None:
            """
            Send the same token from another connection.
            """
            try:
                refresh(reuser, pair.refresh_token, user)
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
            refresh(winner, successor.refresh_token, user)

    def test_older_token_reused_during_rotation(
        self, db: Connection, database_url: str, user: UserResponse, clock: Clock
    ) -> None:
        """
        The same with a token from an earlier rotation, which waits for nothing but the lock on the
        user's row: its own row is free.

        Args:
            db (Connection): The test database connection fixture (the winner's).
            database_url (str): The session's database URL, for the reuser's connection.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        winner: TokenService = TokenService(
            TEST_SETTINGS, InterleavingRepository(database_on(db)), clock
        )
        old: TokenResponse = winner.issue_pair(user)
        current: TokenResponse = refresh(winner, old.refresh_token, user)
        reuses: list[Attempt] = []

        with open_connection(database_url) as connection:
            reuser: TokenService = TokenService(
                TEST_SETTINGS, RefreshTokenRepository(database_on(connection)), clock
            )

            def start_reuse() -> None:
                """
                Start the reuse, and give it time to finish if nothing holds it back.
                """
                reuses.append(Attempt(lambda: refresh(reuser, old.refresh_token, user)))

                assert reuses[0].is_waiting()

            assert isinstance(winner.repository, InterleavingRepository)
            winner.repository.between = start_reuse
            successor: TokenResponse = refresh(winner, current.refresh_token, user)

            assert reuses[0].finish() == "InvalidTokenError"

        with raises(InvalidTokenError):
            refresh(winner, successor.refresh_token, user)

    @mark.parametrize("method", ["consume", "logout", "delete_all_for_user"])
    def test_tokens_wait_for_the_users_row(
        self,
        database_url: str,
        repository: UserRepository,
        token_service: TokenService,
        user: UserResponse,
        clock: Clock,
        method: str,
    ) -> None:
        """
        Consuming a token, a logout and deleting them all each wait for whoever holds the user's
        row, even when no token is locked.

        Args:
            database_url (str): The session's database URL, for the other connection.
            repository (UserRepository): User repository fixture.
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
            method (str): What is called.
        """
        token: str = token_service.issue_pair(user).refresh_token

        with open_connection(database_url) as connection:
            tokens: RefreshTokenRepository = RefreshTokenRepository(database_on(connection))
            calls: dict[str, Callable[[], Any]] = {
                "consume": lambda: tokens.consume(hash_token(token), clock()),
                "logout": lambda: TokenService(TEST_SETTINGS, tokens, clock).revoke_refresh_token(
                    token
                ),
                "delete_all_for_user": lambda: tokens.delete_all_for_user(user.id),
            }

            with repository.transaction():
                repository.lock(user.id)
                call: Attempt = Attempt(calls[method])

                assert call.is_waiting()

            assert call.finish() == "ok"

    @mark.parametrize("way", ["refresh", "logout"])
    def test_login_waits_for_the_end_of_a_reuse(
        self,
        database_url: str,
        auth_service: AuthService,
        user: UserResponse,
        warnings: list[str],
        way: str,
    ) -> None:
        """
        A reuse, at a refresh or a logout, is decided and its tokens deleted under one lock: a
        login that lands in between waits, and its session stays. With the lock let go in the
        middle, the reuse would end a session that came after the decision.

        Args:
            database_url (str): The session's database URL, for the reuse's connection.
            auth_service (AuthService): Auth service fixture, what the login uses.
            user (UserResponse): An active user with the user role.
            warnings (list[str]): The warnings logged.
            way (str): Where the exchanged token is sent again.
        """
        stolen: str = auth_service.login(user.email, USER_PASSWORD).refresh_token
        auth_service.refresh(stolen)
        logins: list[Attempt] = []
        pairs: list[TokenResponse] = []

        with open_connection(database_url) as connection:
            tokens: RefreshTokenRepository = RefreshTokenRepository(database_on(connection))
            reuser: TokenService = TokenService(TEST_SETTINGS, tokens, auth_service.tokens.now)
            delete_all: Callable[[str], None] = tokens.delete_all_for_user

            def delete_after_a_login(user_id: str) -> None:
                """
                Let a login try to get in, then delete.

                Args:
                    user_id (str): The user.
                """
                logins.append(
                    Attempt(lambda: pairs.append(auth_service.login(user.email, USER_PASSWORD)))
                )

                assert logins[0].is_waiting()

                delete_all(user_id)

            with MonkeyPatch.context() as patch:
                patch.setattr(tokens, "delete_all_for_user", delete_after_a_login)

                if way == "logout":
                    reuser.revoke_refresh_token(stolen)
                else:
                    with raises(InvalidTokenError):
                        refresh(reuser, stolen, user)

            assert logins[0].finish() == "ok"

        assert reuses(warnings) == 1
        assert auth_service.refresh(pairs[0].refresh_token).refresh_token

    def test_logout_during_rotation(
        self,
        db: Connection,
        database_url: str,
        user: UserResponse,
        clock: Clock,
        warnings: list[str],
    ) -> None:
        """
        A logout that lands in the middle of a rotation of the same token waits for it, and then
        finds the token exchanged: a reuse, which deletes the token that the rotation stored.
        Without the lock it would delete the old token alone, and leave the new one live.

        Args:
            db (Connection): The test database connection fixture (the rotation's).
            database_url (str): The session's database URL, for the logout's connection.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
            warnings (list[str]): The warnings logged.
        """
        rotating: TokenService = TokenService(
            TEST_SETTINGS, InterleavingRepository(database_on(db)), clock
        )
        token: str = rotating.issue_pair(user).refresh_token
        logouts: list[Attempt] = []

        with open_connection(database_url) as connection:
            other: TokenService = TokenService(
                TEST_SETTINGS, RefreshTokenRepository(database_on(connection)), clock
            )

            def start_logout() -> None:
                """
                Start the logout while the rotation holds the lock.
                """
                logouts.append(Attempt(lambda: other.revoke_refresh_token(token)))

                assert logouts[0].is_waiting()

            assert isinstance(rotating.repository, InterleavingRepository)
            rotating.repository.between = start_logout
            successor: TokenResponse = refresh(rotating, token, user)

            assert logouts[0].finish() == "ok"

        with raises(InvalidTokenError):
            refresh(rotating, successor.refresh_token, user)

        assert reuses(warnings) == 1
        assert db.execute("SELECT COUNT(1) FROM refresh_tokens").fetchone() == (0,)

    def test_rotation_after_a_logout_in_progress(
        self,
        database_url: str,
        token_service: TokenService,
        user: UserResponse,
        warnings: list[str],
    ) -> None:
        """
        A rotation that lands while a logout of the same token holds the lock waits for it, then
        finds nothing to exchange: the token is unknown, which is no reuse.

        Args:
            database_url (str): The session's database URL, for the rotation's connection.
            token_service (TokenService): Token service fixture with the movable clock.
            user (UserResponse): An active user with the user role.
            warnings (list[str]): The warnings logged.
        """
        token: str = token_service.issue_pair(user).refresh_token

        with open_connection(database_url) as connection:
            other: TokenService = TokenService(
                TEST_SETTINGS, RefreshTokenRepository(database_on(connection)), token_service.now
            )

            with token_service.repository.transaction():
                token_service.revoke_refresh_token(token)
                rotation: Attempt = Attempt(lambda: refresh(other, token, user))

                assert rotation.is_waiting()

            assert rotation.finish() == "InvalidTokenError"

        assert reuses(warnings) == 0

    def test_rotation_that_waited_sees_the_block(
        self, database_url: str, auth_service: AuthService, user: UserResponse
    ) -> None:
        """
        A rotation that starts while its user is being blocked waits, then reads the user as they
        are now: no new pair. With a snapshot from before the wait, which is MySQL's default, it
        would see them free to go on.

        Args:
            database_url (str): The session's database URL, for the other connection.
            auth_service (AuthService): Auth service fixture.
            user (UserResponse): An active user with the user role.
        """
        token: str = auth_service.login(user.email, USER_PASSWORD).refresh_token

        with open_connection(database_url) as connection:
            users: UserRepository = UserRepository(database_on(connection))

            with users.transaction():
                users.block(user.id)
                rotation: Attempt = Attempt(lambda: auth_service.refresh(token))

                assert rotation.is_waiting()

            assert rotation.finish() == "UserBlockedError"

    @mark.parametrize("state", ["blocked", "inactive"])
    def test_refused_refresh_leaves_later_sessions_alone(
        self, auth_service: AuthService, service: UserService, user: UserResponse, state: str
    ) -> None:
        """
        A refresh by a user who may not log in gives no pair and ends the token (the refusal is
        raised after the commit, not inside the transaction). Sent again once they may, it is only
        refused: it was exchanged for nothing, so it is no reuse, and the session that they opened
        meanwhile goes on.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
            state (str): Why the user is refused.
        """
        token: str = auth_service.login(user.email, USER_PASSWORD).refresh_token

        # Straight in the repository: the service would end the tokens of an inactive user.
        if state == "blocked":
            service.repository.block(user.id)
        else:
            service.repository.inactivate(user.id)

        with raises(UserBlockedError if state == "blocked" else UserInactiveError):
            auth_service.refresh(token)

        assert auth_service.tokens.repository.get(hash_token(token)) is None

        service.reactivate_user(user.id)
        later: str = auth_service.login(user.email, USER_PASSWORD).refresh_token

        with raises(InvalidTokenError):
            auth_service.refresh(token)

        assert auth_service.refresh(later).refresh_token

    def test_token_exchanged_before_a_block_is_still_a_reuse(
        self, auth_service: AuthService, service: UserService, user: UserResponse
    ) -> None:
        """
        A block deletes nothing by itself: a copy of a token that was exchanged before it still ends
        every session after the unblock, the newer ones included.

        Args:
            auth_service (AuthService): Auth service fixture.
            service (UserService): User service fixture.
            user (UserResponse): An active user with the user role.
        """
        stolen: str = auth_service.login(user.email, USER_PASSWORD).refresh_token
        successor: str = auth_service.refresh(stolen).refresh_token

        service.repository.block(user.id)

        with raises(UserBlockedError):
            auth_service.refresh(successor)

        service.unblock_user(user.id)
        later: str = auth_service.login(user.email, USER_PASSWORD).refresh_token

        for token in (stolen, later):
            with raises(InvalidTokenError):
                auth_service.refresh(token)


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

        assert auth_service.authenticate(pair.access_token).user.id == user.id

    def test_login_normalizes_email(self, auth_service: AuthService, user: UserResponse) -> None:
        """
        The email typed in the login form is matched case-insensitively.

        Args:
            auth_service (AuthService): Auth service fixture.
            user (UserResponse): An active user with the user role.
        """
        pair: TokenResponse = auth_service.login("  BIA@Example.com ", USER_PASSWORD)

        assert auth_service.authenticate(pair.access_token).user.id == user.id

    def test_login_deletes_the_users_expired_tokens(
        self,
        db: Connection,
        auth_service: AuthService,
        admin: UserResponse,
        user: UserResponse,
        clock: Clock,
    ) -> None:
        """
        A login removes the user's expired refresh tokens, revoked or not, so the table does not
        grow forever; live ones and other users' stay.

        Args:
            db (Connection): The test database connection fixture.
            auth_service (AuthService): Auth service fixture.
            admin (UserResponse): An active admin.
            user (UserResponse): An active user with the user role.
            clock (Clock): The movable clock fixture.
        """
        tokens: TokenService = auth_service.tokens

        tokens.issue_pair(user)
        tokens.revoke_refresh_token(tokens.issue_pair(user).refresh_token)
        tokens.issue_pair(admin)
        clock.advance(days=1)
        live: TokenResponse = tokens.issue_pair(user)
        clock.advance(days=TEST_SETTINGS.refresh_token_days - 1)  # the first ones expire now

        auth_service.login("bia@example.com", USER_PASSWORD)

        assert db.execute(
            "SELECT user_id, COUNT(1) FROM refresh_tokens GROUP BY user_id ORDER BY 2"
        ).fetchall() == [(admin.id, 1), (user.id, 2)]
        assert auth_service.refresh(live.refresh_token).access_token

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
