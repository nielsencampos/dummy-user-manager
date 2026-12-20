"""
Concurrency Tests

What happens when a user changes while another request is checking a password (no connection is
held then, so nothing stops it), when two requests race for the last usable admin, and that no
request keeps a connection while it does slow work.

Each request is a service on its own connection. The races are staged, not left to luck: one side
runs inside the other's bcrypt check, or holds its locks until the other is seen waiting.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from threading import Thread
from time import sleep
from typing import Any, Final
from uuid import UUID

from fastapi.testclient import TestClient
from httpx2 import MockTransport, Request, Response
from loguru import logger
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.api.dependencies import get_db, get_pwned_passwords_client
from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import (
    IncorrectPasswordError,
    InvalidCredentialsError,
    LastAdminError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
)
from dummy_user_manager.db import Connection, Database, Pool, engine_for, open_pool
from dummy_user_manager.db.engines import mysql, postgresql
from dummy_user_manager.main import app
from dummy_user_manager.repositories import (
    InviteRepository,
    PersonalTokenRepository,
    RefreshTokenRepository,
    UserRepository,
)
from dummy_user_manager.schemas import PasswordChange, Role, UserCreate, UserResponse, UserUpdate
from dummy_user_manager.services import (
    AuthService,
    PersonalTokenService,
    TokenService,
    UserService,
    user_service,
)

from .conftest import (
    ADMIN_PASSWORD,
    TEST_SETTINGS,
    USER_PASSWORD,
    Clock,
    PwnedRange,
    database_on,
    limit_lock_wait,
    open_connection,
    same,
)

NEW_PASSWORD: Final[str] = "Novo@12345"
# Enough for a bcrypt check and for a statement that nothing holds back.
WAIT_SECONDS: Final[float] = 1.5


class Attempt:
    """
    A call on another thread: a second request, whose outcome the test looks at later.
    """

    def __init__(self, call: Callable[[], Any]) -> None:
        """
        Start the call.

        Args:
            call (Callable[[], Any]): The call.
        """
        self.outcome: str = "ok"
        self._call: Callable[[], Any] = call
        self._thread: Thread = Thread(target=self._run)
        self._thread.start()

    def _run(self) -> None:
        """
        Run the call and keep the name of the exception it raises, if any.
        """
        try:
            self._call()
        except Exception as exception:  # noqa: BLE001 - the test compares the name
            self.outcome = type(exception).__name__

    def is_waiting(self) -> bool:
        """
        Give the call time to finish, and tell whether something holds it back.

        Returns:
            bool: True when it is still running.
        """
        self._thread.join(WAIT_SECONDS)

        return self._thread.is_alive()

    def finish(self) -> str:
        """
        Wait for the call to end.

        Returns:
            str: "ok", or the name of the exception it raised.
        """
        self._thread.join()

        return self.outcome


@fixture()
def other(database_url: str, db: Connection, clock: Clock) -> Iterator[AuthService]:
    """
    Another request's services, on their own connection.

    Args:
        database_url (str): The session's database URL.
        db (Connection): The test database connection fixture, so this one closes first.
        clock (Clock): The movable clock, shared with the first request's token service.

    Yields:
        AuthService: The services.
    """
    connection: Connection = open_connection(database_url)
    limit_lock_wait(connection)
    database: Database = database_on(connection)
    tokens: RefreshTokenRepository = RefreshTokenRepository(database)

    users: UserRepository = UserRepository(database)

    yield AuthService(
        UserService(users, tokens, InviteRepository(database)),
        TokenService(TEST_SETTINGS, tokens, clock),
        PersonalTokenService(PersonalTokenRepository(database), users, clock),
    )

    connection.close()


@fixture()
def after_check(monkeypatch: MonkeyPatch) -> list[Callable[[], Any]]:
    """
    What other requests do right after the next bcrypt check, before its result is used.

    Args:
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

    Returns:
        list[Callable[[], Any]]: The calls to make, emptied by the first check.
    """
    calls: list[Callable[[], Any]] = []
    real_checkpw: Callable[[bytes, bytes], bool] = user_service.checkpw

    def checkpw(password: bytes, hashed: bytes) -> bool:
        """
        Check the password, then let the other requests run.

        Args:
            password (bytes): The password.
            hashed (bytes): The bcrypt hash.

        Returns:
            bool: The real result.
        """
        result: bool = real_checkpw(password, hashed)

        while calls:
            calls.pop(0)()

        return result

    monkeypatch.setattr(user_service, "checkpw", checkpw)

    return calls


def live_tokens(db: Connection) -> int:
    """
    Count the refresh tokens that still work.

    Args:
        db (Connection): The test database connection fixture.

    Returns:
        int: The number of tokens not revoked.
    """
    row: tuple[Any, ...] | None = db.execute(
        "SELECT COUNT(1) FROM refresh_tokens WHERE revoked_at IS NULL"
    ).fetchone()

    assert row is not None

    return row[0]


def access_token(client: TestClient, user: UserResponse) -> str:
    """
    Log a user in through the API.

    Args:
        client (TestClient): The test client.
        user (UserResponse): The user, whose password is USER_PASSWORD.

    Returns:
        str: The access token.
    """
    login: Response = client.post(
        "/auth/token", data={"username": user.email, "password": USER_PASSWORD}
    )

    return login.json()["access_token"]


class TestLoginRaces:
    """
    Tests for a login whose user changes between the password check and the new session.
    """

    def test_password_changed_during_the_check(
        self,
        db: Connection,
        auth_service: AuthService,
        other: AuthService,
        user: UserResponse,
        after_check: list[Callable[[], Any]],
    ) -> None:
        """
        The old password, right when it was checked, is refused when it changed since, and leaves
        no session behind.
        """
        after_check.append(
            lambda: other.users.update_user(user.id, UserUpdate(password=NEW_PASSWORD))
        )

        with raises(InvalidCredentialsError):
            auth_service.login(user.email, USER_PASSWORD)

        assert live_tokens(db) == 0

    @mark.parametrize(
        ("change", "error"),
        [
            ("inactivate", UserInactiveError),
            ("block", UserBlockedError),
            ("delete", InvalidCredentialsError),
        ],
    )
    def test_access_lost_during_the_check(
        self,
        db: Connection,
        auth_service: AuthService,
        other: AuthService,
        user: UserResponse,
        after_check: list[Callable[[], Any]],
        change: str,
        error: type[Exception],
    ) -> None:
        """
        A user blocked, inactivated or deleted during the check gets the answer of their new
        state, and no session.
        """
        after_check.append(lambda: getattr(other.users.repository, change)(user.id))

        with raises(error):
            auth_service.login(user.email, USER_PASSWORD)

        assert live_tokens(db) == 0

    def test_deleted_during_a_wrong_password(
        self,
        auth_service: AuthService,
        other: AuthService,
        user: UserResponse,
        after_check: list[Callable[[], Any]],
    ) -> None:
        """
        A wrong password for a user deleted meanwhile is still the usual 401, not a 404 or a 500.
        """
        after_check.append(lambda: other.users.delete_user(user.id))

        with raises(InvalidCredentialsError):
            auth_service.login(user.email, "Wrong@1234")

    def test_login_waits_for_a_password_change_in_progress(
        self, db: Connection, service: UserService, other: AuthService, user: UserResponse
    ) -> None:
        """
        A login that lands while a password change is open (written, not committed) waits for it
        and is refused. Without the lock on the user's row it would read the old hash, and its
        session would outlive the change.
        """
        with service.repository.transaction():
            service.repository.update(user.id, {"password": "another-hash"})
            service.tokens.delete_all_for_user(user.id)

            login: Attempt = Attempt(lambda: other.login(user.email, USER_PASSWORD))

            assert login.is_waiting()

        assert login.finish() == "InvalidCredentialsError"
        assert live_tokens(db) == 0

    def test_password_change_waits_for_a_login_in_progress(
        self, db: Connection, service: UserService, other: AuthService, user: UserResponse
    ) -> None:
        """
        A password change that lands while a login is storing its session waits for it, then
        revokes that session too.
        """
        changes: list[Attempt] = []
        payload: PasswordChange = PasswordChange(
            current_password=USER_PASSWORD, new_password=NEW_PASSWORD
        )

        def start_session(current: UserResponse) -> None:
            """
            Store the session once the password change is waiting.

            Args:
                current (UserResponse): The user who logged in.
            """
            changes.append(Attempt(lambda: other.users.change_password(user.id, payload)))

            assert changes[0].is_waiting()

            service.tokens.create("session", current.id, Clock().current)

        service.login(user.email, USER_PASSWORD, start_session)

        assert changes[0].finish() == "ok"
        assert live_tokens(db) == 0


class TestPasswordChangeRaces:
    """
    Tests for a password change whose user changes after the current password was checked.
    """

    PAYLOAD: Final[PasswordChange] = PasswordChange(
        current_password=USER_PASSWORD, new_password=NEW_PASSWORD
    )

    def test_password_changed_during_the_check(
        self,
        service: UserService,
        other: AuthService,
        user: UserResponse,
        after_check: list[Callable[[], Any]],
    ) -> None:
        """
        The second of two changes with the same current password is refused: an admin's reset is
        not undone by whoever still knows the old password.
        """
        after_check.append(
            lambda: other.users.update_user(user.id, UserUpdate(password="Reset@1234"))
        )

        with raises(IncorrectPasswordError):
            service.change_password(user.id, self.PAYLOAD)

        assert service.login(user.email, "Reset@1234", same).id == user.id

    @mark.parametrize(
        ("change", "error"),
        [
            ("inactivate", UserInactiveError),
            ("block", UserBlockedError),
            ("delete", UserNotFoundError),
        ],
    )
    def test_access_lost_during_the_check(
        self,
        service: UserService,
        other: AuthService,
        user: UserResponse,
        after_check: list[Callable[[], Any]],
        change: str,
        error: type[Exception],
    ) -> None:
        """
        A user who lost access during the check cannot change the password any more.
        """
        after_check.append(lambda: getattr(other.users.repository, change)(user.id))

        with raises(error):
            service.change_password(user.id, self.PAYLOAD)

    def test_waits_for_another_change_in_progress(
        self, service: UserService, other: AuthService, user: UserResponse
    ) -> None:
        """
        A change that lands while another one is open (written, not committed) waits for it and is
        refused. Without the lock it would read the old hash and overwrite the new password.
        """
        with service.repository.transaction():
            service.repository.update(user.id, {"password": "another-hash"})

            change: Attempt = Attempt(lambda: other.users.change_password(user.id, self.PAYLOAD))

            assert change.is_waiting()

        assert change.finish() == "IncorrectPasswordError"
        assert service.repository.get_by_id(user.id)["password"] == "another-hash"

    def test_wrong_current_passwords_at_once(
        self,
        database_url: str,
        service: UserService,
        user: UserResponse,
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        Five wrong current passwords at once, with a limit of 3, end with a count of 5 and one
        block: each count is made in its own UPDATE, and the block reads the state again under the
        user's lock, held here a moment before blocking. Without the lock or the transaction, the
        three that reached the limit would each block, and log it.
        """
        monkeypatch.setenv("MAX_LOGIN_ATTEMPTS", "3")
        real_block: Callable[[UserRepository, str], None] = UserRepository.block

        def slow_block(repository: UserRepository, user_id: str) -> None:
            """
            Wait, so that the other attempts reach the block meanwhile, then block.

            Args:
                repository (UserRepository): The repository.
                user_id (str): The UUID of the user.
            """
            sleep(WAIT_SECONDS / 3)
            real_block(repository, user_id)

        monkeypatch.setattr(UserRepository, "block", slow_block)
        connections: list[Connection] = [open_connection(database_url) for _ in range(5)]
        messages: list[str] = []
        sink: int = logger.add(messages.append, level="WARNING", format="{message}")

        try:
            services: list[UserService] = []

            for connection in connections:
                limit_lock_wait(connection)
                database: Database = database_on(connection)
                services.append(
                    UserService(
                        UserRepository(database),
                        RefreshTokenRepository(database),
                        InviteRepository(database),
                    )
                )

            with service.repository.transaction():
                service.repository.lock(user.id)

                attempts: list[Attempt] = [
                    Attempt(
                        lambda each=each: each.change_password(
                            user.id,
                            PasswordChange(
                                current_password="Wrong@1234", new_password=NEW_PASSWORD
                            ),
                        )
                    )
                    for each in services
                ]

                assert attempts[-1].is_waiting()

            outcomes: list[str] = [attempt.finish() for attempt in attempts]
        finally:
            logger.remove(sink)

            for connection in connections:
                connection.close()

        stored: dict[str, Any] = service.repository.get_by_id(user.id)

        assert outcomes == ["IncorrectPasswordError"] * 5
        assert (stored["failed_login_attempts"], stored["is_blocked"]) == (5, True)
        assert sum("User blocked after" in message for message in messages) == 1

    @mark.parametrize(
        ("change", "status_code"), [("inactivate", 403), ("block", 403), ("delete", 401)]
    )
    def test_the_route_answers_like_the_next_request_would(
        self,
        client: TestClient,
        other: AuthService,
        user: UserResponse,
        after_check: list[Callable[[], Any]],
        change: str,
        status_code: int,
    ) -> None:
        """
        PUT /users/me/password answers 403 or 401, as any later request with that token, not 500.
        """
        token: str = access_token(client, user)
        after_check.append(lambda: getattr(other.users.repository, change)(user.id))

        response: Response = client.put(
            "/users/me/password",
            json=self.PAYLOAD.model_dump(),
            headers={"Authorization": f"Bearer {token}"},
        )

        assert response.status_code == status_code


def test_profile_update_of_a_user_deleted_meanwhile(
    client: TestClient, user: UserResponse, monkeypatch: MonkeyPatch
) -> None:
    """
    PUT /users/me answers 401, not 500, when the user is deleted after the token was checked.
    """
    token: str = access_token(client, user)
    real_update: Callable[..., UserResponse] = UserService.update_profile

    def delete_then_update(service: UserService, user_id: str, payload: Any) -> UserResponse:
        """
        Delete the user, then run the real update.

        Args:
            service (UserService): The request's service.
            user_id (str): The UUID of the user.
            payload (Any): The update.

        Returns:
            UserResponse: Never: the user is gone.
        """
        service.repository.delete(user_id)

        return real_update(service, user_id, payload)

    monkeypatch.setattr(UserService, "update_profile", delete_then_update)

    response: Response = client.put(
        "/users/me", json={"name": "Bia Lima"}, headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


class TestLastUsableAdmin:
    """
    Tests for the last admin who can log in, under attack and in races.
    """

    @fixture(autouse=True)
    def one_attempt(self, monkeypatch: MonkeyPatch) -> None:
        """
        Make one wrong password enough to block a user.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        monkeypatch.setenv("MAX_LOGIN_ATTEMPTS", "1")

    @fixture()
    def second_admin(self, service: UserService, admin: UserResponse) -> UserResponse:
        """
        A second active admin.

        Args:
            service (UserService): User service fixture.
            admin (UserResponse): The first one.

        Returns:
            UserResponse: The second one.
        """
        return service.create_admin(
            UserCreate(name="Otto Admin", email="otto@example.com", password=ADMIN_PASSWORD)
        )

    def test_is_never_blocked(
        self, client: TestClient, service: UserService, admin: UserResponse
    ) -> None:
        """
        Wrong passwords never block the only admin: each one gets the usual 401 and logs a
        warning, and the right password still works and resets the count.
        """
        messages: list[str] = []
        sink: int = logger.add(messages.append, level="WARNING", format="{message}")

        try:
            for _ in range(3):
                refused: Response = client.post(
                    "/auth/token", data={"username": admin.email, "password": "Wrong@1234"}
                )

                assert refused.status_code == 401
                assert refused.json() == {"detail": "Invalid credentials."}
        finally:
            logger.remove(sink)

        assert sum("Last usable admin not blocked" in message for message in messages) == 3

        stored: dict[str, Any] = service.repository.get_by_id(admin.id)

        assert (stored["is_blocked"], stored["failed_login_attempts"]) == (False, 3)
        assert service.login(admin.email, ADMIN_PASSWORD, same).id == admin.id
        assert service.repository.get_by_id(admin.id)["failed_login_attempts"] == 0

    def test_an_admin_is_blocked_while_another_is_usable(
        self, service: UserService, admin: UserResponse, second_admin: UserResponse
    ) -> None:
        """
        With two usable admins the first attacked is blocked, and the one left is not.
        """
        for email in (admin.email, second_admin.email):
            with raises(InvalidCredentialsError):
                service.login(email, "Wrong@1234", same)

        assert service.get_user(admin.id).is_blocked
        assert not service.get_user(second_admin.id).is_blocked

    def test_removal_does_not_wait_for_a_plain_user(
        self,
        service: UserService,
        other: AuthService,
        admin: UserResponse,
        user: UserResponse,
    ) -> None:
        """
        Locking the admins does not wait for a login of someone who is not one. MySQL locks every
        row it reads, so there it must read only the admins.
        """
        second: UserResponse = service.create_admin(
            UserCreate(name="Otto Lima", email="otto@example.com", password=ADMIN_PASSWORD)
        )

        with service.repository.transaction():
            service.repository.lock(user.id)
            removal: Attempt = Attempt(lambda: other.users.inactivate_user(second.id))

            assert not removal.is_waiting()

        assert removal.finish() == "ok"

    def test_two_admins_attacked_at_once_leave_one(
        self,
        service: UserService,
        other: AuthService,
        admin: UserResponse,
        second_admin: UserResponse,
    ) -> None:
        """
        While one request is blocking an admin (admins locked, not committed), the request about
        to block the other one waits, then finds it is the last and leaves it alone.
        """
        with service.repository.transaction():
            assert service.repository.lock_active_admins() == {admin.id, second_admin.id}

            service.repository.block(admin.id)

            attack: Attempt = Attempt(lambda: other.login(second_admin.email, "Wrong@1234"))

            assert attack.is_waiting()

        assert attack.finish() == "InvalidCredentialsError"
        assert service.get_user(admin.id).is_blocked
        assert not service.get_user(second_admin.id).is_blocked

    def test_the_last_admin_is_removed_while_attacked(
        self,
        service: UserService,
        other: AuthService,
        admin: UserResponse,
        second_admin: UserResponse,
    ) -> None:
        """
        An inactivation that lands while the other admin is being blocked waits, then is refused.
        """
        with service.repository.transaction():
            service.repository.lock_active_admins()
            service.repository.block(admin.id)

            removal: Attempt = Attempt(lambda: other.users.inactivate_user(second_admin.id))

            assert removal.is_waiting()

        assert removal.finish() == "LastAdminError"

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_a_blocked_admin_does_not_count(
        self,
        service: UserService,
        admin: UserResponse,
        second_admin: UserResponse,
        action: str,
    ) -> None:
        """
        With the other admin blocked, the usable one cannot be removed; the blocked one can.
        """
        actions: dict[str, Callable[[str], Any]] = {
            "inactivate": service.inactivate_user,
            "delete": service.delete_user,
            "demote": lambda user_id: service.update_user(user_id, UserUpdate(role=Role.USER)),
        }

        service.repository.block(second_admin.id)

        with raises(LastAdminError):
            actions[action](admin.id)

        actions[action](second_admin.id)

        assert service.get_user(admin.id).is_active

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_the_user_is_read_after_the_lock(
        self,
        service: UserService,
        other: AuthService,
        admin: UserResponse,
        user: UserResponse,
        monkeypatch: MonkeyPatch,
        action: str,
    ) -> None:
        """
        A plain user who becomes the only admin right before the lock is protected: their role
        counts as it is under the lock, not as the request first saw it.
        """
        actions: dict[str, Callable[[str], Any]] = {
            "inactivate": service.inactivate_user,
            "delete": service.delete_user,
            "demote": lambda user_id: service.update_user(user_id, UserUpdate(role=Role.USER)),
        }
        real_lock: Callable[[], set[str]] = service.repository.lock_active_admins

        def swap_then_lock() -> set[str]:
            """
            Promote the user and inactivate the admin from another request, then lock.

            Returns:
                set[str]: The UUIDs of the usable admins.
            """
            other.users.update_user(user.id, UserUpdate(role=Role.ADMIN))
            other.users.inactivate_user(admin.id)

            return real_lock()

        monkeypatch.setattr(service.repository, "lock_active_admins", swap_then_lock)

        with raises(LastAdminError):
            actions[action](user.id)

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_a_removal_waits_for_a_promotion(
        self,
        service: UserService,
        other: AuthService,
        user: UserResponse,
        database_url: str,
        action: str,
    ) -> None:
        """
        A plain user who is being promoted (written, not committed) while the only admin goes away
        is protected too. The removal finds no other admin, so this user's role decides, and it
        waits to know it. Without the lock on their row it would read the old role, and leave the
        system without an admin.
        """
        second: UserResponse = service.create_user(
            UserCreate(name="Caio Lima", email="caio@example.com", password=USER_PASSWORD)
        )
        # MySQL reads the admins by ID: while it waits for the admin, it went past this user.
        target, only_admin = sorted([user, second], key=lambda one: UUID(one.id))
        removals: dict[str, Callable[[str], Any]] = {
            "inactivate": other.users.inactivate_user,
            "delete": other.users.delete_user,
            "demote": lambda user_id: other.users.update_user(user_id, UserUpdate(role=Role.USER)),
        }

        service.update_user(only_admin.id, UserUpdate(role=Role.ADMIN))

        connection: Connection = open_connection(database_url)
        promotion: UserRepository = UserRepository(database_on(connection))

        try:
            with promotion.transaction():
                with service.repository.transaction():
                    service.repository.inactivate(only_admin.id)

                    removal: Attempt = Attempt(lambda: removals[action](target.id))

                    assert removal.is_waiting()

                    promotion.update(target.id, {"role": "admin"})

                assert removal.is_waiting()

            assert removal.finish() == "LastAdminError"
        finally:
            connection.close()

        assert service.get_user(target.id).is_active

    @mark.parametrize("change", ["reactivate", "inactivate", "block"])
    def test_a_state_changed_after_the_count_wins(
        self, service: UserService, user: UserResponse, monkeypatch: MonkeyPatch, change: str
    ) -> None:
        """
        A user unblocked (the count back to 0), inactivated or blocked between the count and the
        lock is left as that other request put them.
        """
        real_lock: Callable[[], set[str]] = service.repository.lock_active_admins
        states: list[dict[str, Any]] = []

        def change_then_lock() -> set[str]:
            """
            Change the user, then lock the admins.

            Returns:
                set[str]: The UUIDs of the usable admins.
            """
            states.append(getattr(service.repository, change)(user.id) or {})

            return real_lock()

        monkeypatch.setattr(service.repository, "lock_active_admins", change_then_lock)

        with raises(InvalidCredentialsError):
            service.login(user.email, "Wrong@1234", same)

        stored: dict[str, Any] = service.repository.get_by_id(user.id)

        assert len(states) == 1
        assert stored["is_blocked"] is (change == "block")
        assert stored["is_active"] is (change != "inactivate")


class TestNoIdleConnection:
    """
    Tests that no request keeps a connection while it hashes a password or asks Pwned Passwords.
    """

    @fixture()
    def pool(self, database_url: str, monkeypatch: MonkeyPatch) -> Iterator[Pool]:
        """
        A pool with a single connection: whoever keeps it starves everyone else.

        Args:
            database_url (str): The session's database URL.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

        Yields:
            Pool: The pool.
        """
        for engine in (mysql, postgresql):
            monkeypatch.setattr(engine, "POOL_MAX_SIZE", 1)
            monkeypatch.setattr(engine, "POOL_TIMEOUT_SECONDS", 1.0)

        pool: Pool = open_pool(database_url)

        yield pool

        pool.close()

    @fixture()
    def slow_steps(
        self,
        client: TestClient,
        database_url: str,
        pool: Pool,
        pwned_range: PwnedRange,
        monkeypatch: MonkeyPatch,
    ) -> Iterator[list[str]]:
        """
        Run the app on the one-connection pool, and borrow that connection during every slow
        step: the step fails when the request holds it.

        Args:
            client (TestClient): The test client, whose overrides are changed here.
            database_url (str): The session's database URL.
            pool (Pool): The one-connection pool.
            pwned_range (PwnedRange): The fake range API.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

        Yields:
            list[str]: The slow steps that ran, in order.
        """
        steps: list[str] = []

        def watched(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
            """
            Wrap a slow call, so it needs the pool's only connection.

            Args:
                name (str): The step's name.
                real (Callable[..., Any]): The call.

            Returns:
                Callable[..., Any]: The wrapped call.
            """

            def call(*arguments: Any) -> Any:
                """
                Borrow the connection and give it back, then make the call.

                Args:
                    *arguments (Any): The call's arguments.

                Returns:
                    Any: The call's result.
                """
                with pool.connection() as connection:
                    connection.execute("SELECT 1")

                steps.append(name)

                return real(*arguments)

            return call

        def range_api(request: Request) -> Response:
            """
            Answer as the fake range API.

            Args:
                request (Request): The request.

            Returns:
                Response: The answer.
            """
            return watched("breach", pwned_range)(request)

        pwned: PwnedPasswordsClient = PwnedPasswordsClient(MockTransport(range_api))
        database: Database = Database(pool.connection, engine_for(database_url))

        monkeypatch.setattr(user_service, "checkpw", watched("check", user_service.checkpw))
        monkeypatch.setattr(user_service, "hashpw", watched("hash", user_service.hashpw))
        app.dependency_overrides[get_db] = lambda: database
        app.dependency_overrides[get_pwned_passwords_client] = lambda: pwned

        yield steps

        pwned.close()

    def test_every_route_with_a_password(
        self, client: TestClient, admin: UserResponse, slow_steps: list[str]
    ) -> None:
        """
        Login, create, update, password change and accepting an invite all run their slow steps
        with the pool's only connection free.
        """
        login: Response = client.post(
            "/auth/token", data={"username": admin.email, "password": ADMIN_PASSWORD}
        )

        assert login.status_code == 200
        assert slow_steps == ["check"]

        headers: dict[str, str] = {"Authorization": f"Bearer {login.json()['access_token']}"}
        created: Response = client.post(
            "/users",
            json={"name": "Alice Silva", "email": "alice@example.com", "password": "Secret@123"},
            headers=headers,
        )

        assert created.status_code == 201
        assert slow_steps == ["check", "breach", "hash"]

        updated: Response = client.put(
            f"/users/{created.json()['id']}", json={"password": NEW_PASSWORD}, headers=headers
        )

        assert updated.status_code == 200
        assert slow_steps[3:] == ["breach", "hash"]

        changed: Response = client.put(
            "/users/me/password",
            json={"current_password": ADMIN_PASSWORD, "new_password": NEW_PASSWORD},
            headers=headers,
        )

        assert changed.status_code == 204
        assert slow_steps[5:] == ["check", "breach", "hash"]

        pending: Response = client.post(
            "/users", json={"name": "Pia Nunes", "email": "pia@example.com"}, headers=headers
        )

        assert pending.status_code == 201
        assert slow_steps[8:] == ["hash"]

        invite: Response = client.post(f"/users/{pending.json()['id']}/invite", headers=headers)
        accepted: Response = client.post(
            "/auth/accept-invite",
            json={"invite": invite.json()["invite"], "password": NEW_PASSWORD},
        )

        assert accepted.status_code == 204
        assert slow_steps[9:] == ["breach", "hash"]

    def test_repositories_share_the_connection_of_a_transaction(
        self, database_url: str, pool: Pool, user: UserResponse
    ) -> None:
        """
        Inside one repository's transaction the other repository uses the same connection (the
        pool has no second one to give), and a failure undoes the work of both.
        """
        database: Database = Database(pool.connection, engine_for(database_url))
        users: UserRepository = UserRepository(database)
        tokens: RefreshTokenRepository = RefreshTokenRepository(database)

        with raises(RuntimeError), users.transaction():
            users.block(user.id)
            tokens.create("hash", user.id, Clock().current)

            raise RuntimeError("undo")

        assert users.get_by_id(user.id)["is_blocked"] is False
        assert tokens.get("hash") is None
