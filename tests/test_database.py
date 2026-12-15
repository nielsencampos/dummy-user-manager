"""
Database Wiring Tests

Tests for DATABASE_URL, the scripts' connection helpers, and the application lifespan on a real
pool: startup opens it, requests borrow from it, the first admin is created through it, and
shutdown closes it.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from traceback import format_exception
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from loguru import logger
from psycopg import Connection, OperationalError
from pytest import CaptureFixture, MonkeyPatch, fixture, mark, raises

from dummy_user_manager import main
from dummy_user_manager._scripts import migrate
from dummy_user_manager.api.dependencies import (
    get_auth_settings,
    get_breach_check_mode,
    get_pwned_passwords_client,
)
from dummy_user_manager.core import ConfigurationError, load_database_url
from dummy_user_manager.db import connection as db_connection
from dummy_user_manager.db import open_pool, wait_for_database
from dummy_user_manager.main import app
from dummy_user_manager.schemas import Role, UserCreate
from dummy_user_manager.services import UserService

from .conftest import ADMIN_PASSWORD, TEST_SETTINGS, USER_PASSWORD


class TestDatabaseUrl:
    """
    Tests for load_database_url.
    """

    def test_missing(self, monkeypatch: MonkeyPatch) -> None:
        """
        A missing DATABASE_URL stops startup with a message that says what to set.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        monkeypatch.delenv("DATABASE_URL", raising=False)

        with raises(ConfigurationError, match="DATABASE_URL is not set"):
            load_database_url()

    def test_wrong_scheme(self, monkeypatch: MonkeyPatch) -> None:
        """
        A URL for another database is refused, and the message does not echo it (it may hold a
        password).

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        monkeypatch.setenv("DATABASE_URL", "mysql://app:s3cret@db/users")

        with raises(ConfigurationError) as caught:
            load_database_url()

        assert "s3cret" not in str(caught.value)

    @mark.parametrize(
        "url", ["postgresql://app:s3cret%zz@db/users", "postgresql://app:s3cret@db/users?nope=1"]
    )
    def test_malformed_url(self, monkeypatch: MonkeyPatch, url: str) -> None:
        """
        A URL libpq cannot parse (a stray `%` in the password, an unknown option) is a
        configuration error too, without the driver's message, which quotes the URL.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            url (str): The malformed URL.
        """
        monkeypatch.setenv("DATABASE_URL", url)

        with raises(ConfigurationError, match="not a valid PostgreSQL URL") as caught:
            load_database_url()

        assert "s3cret" not in str(caught.value)
        assert caught.value.__suppress_context__

    def test_accepts_both_schemes(self, monkeypatch: MonkeyPatch) -> None:
        """
        postgresql:// and postgres:// are both accepted, surrounding spaces trimmed.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        for url in ("postgresql://app:pw@db:5432/users", "postgres://app:pw@db/users"):
            monkeypatch.setenv("DATABASE_URL", f"  {url} ")

            assert load_database_url() == url


class TestWaitForDatabase:
    """
    Tests for wait_for_database, which `uv run migrate` runs first.
    """

    def test_returns_when_the_database_answers(self, database_url: str) -> None:
        """
        A reachable database returns at once.

        Args:
            database_url (str): The session's database URL.
        """
        wait_for_database(database_url, timeout=5)

    def test_gives_up_after_the_timeout(self) -> None:
        """
        A database that never answers raises once the timeout is over.
        """
        with raises(OperationalError):
            wait_for_database("postgresql://nobody:pw@127.0.0.1:1/none", timeout=0)

    def test_retries_until_the_database_answers(
        self, database_url: str, monkeypatch: MonkeyPatch
    ) -> None:
        """
        A refused connection is retried after a pause, until the database answers.

        Args:
            database_url (str): The session's database URL.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        attempts: list[str] = []
        pauses: list[float] = []
        real_connect: Any = db_connection.connect

        def flaky_connect(url: str, **kwargs: Any) -> Any:
            """
            Refuse the first two attempts, then connect for real.

            Args:
                url (str): The URL.
                **kwargs (Any): The connection options.

            Returns:
                Any: The connection.

            Raises:
                OperationalError: On the first two attempts.
            """
            attempts.append(url)

            if len(attempts) < 3:
                raise OperationalError("not ready")

            return real_connect(url, **kwargs)

        monkeypatch.setattr(db_connection, "connect", flaky_connect)
        monkeypatch.setattr(db_connection, "sleep", pauses.append)

        wait_for_database(database_url, timeout=60)

        assert len(attempts) == 3
        assert pauses == [db_connection.WAIT_INTERVAL_SECONDS] * 2

    def test_migrate_command_gives_up(
        self, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        `uv run migrate` on a database that never answers exits with a message that leaves the
        URL out.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:s3cret@127.0.0.1:1/none")
        monkeypatch.setattr(migrate, "WAIT_SECONDS", 0.0)

        with raises(SystemExit) as exit_info:
            migrate.main()

        err: str = capsys.readouterr().err

        assert exit_info.value.code == 1
        assert "did not accept connections" in err
        assert "s3cret" not in err


@fixture()
def app_env(
    monkeypatch: MonkeyPatch, database_url: str, db: Connection[Any], tmp_path: Path
) -> Iterator[None]:
    """
    The environment the lifespan reads, on the test database, with a first admin to create.
    Depends on `db` so the tables are emptied afterwards; the settings the app cached from this
    environment are dropped too.

    Args:
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        database_url (str): The session's database URL.
        db (Connection[Any]): The test database connection fixture (for its cleanup).
        tmp_path (Path): Pytest's per-test temporary directory, for the logs.

    Yields:
        None: Control, with the environment set.
    """
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("JWT_SECRET_KEY", TEST_SETTINGS.secret_key)
    monkeypatch.setenv("BREACHED_PASSWORD_CHECK", "off")
    monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
    monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
    monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)
    monkeypatch.setenv("LOGS_PATH", str(tmp_path))
    # The lifespan's logger setup is global; the other tests keep loguru's default.
    monkeypatch.setattr(main, "setup_logger", lambda level: None)
    app.dependency_overrides.clear()

    yield

    get_auth_settings.cache_clear()
    get_breach_check_mode.cache_clear()

    # A startup that failed leaves the shared client open: the lifespan only closes it on shutdown.
    if get_pwned_passwords_client.cache_info().currsize:
        get_pwned_passwords_client().close()
        get_pwned_passwords_client.cache_clear()


def test_pool_gives_up_dead_connections(database_url: str) -> None:
    """
    A connection whose server vanished ends in seconds, not after the system's hours: the one
    readiness query would stay on it, and the pod out of service, with the database back.

    Args:
        database_url (str): The session's database URL.
    """
    with open_pool(database_url) as pool, pool.connection() as connection:
        parameters: dict[str, str] = connection.info.get_parameters()

    assert parameters["tcp_user_timeout"] == "10000"
    assert parameters["keepalives_idle"] == "5"


class TestLifespan:
    """
    Tests for the application started as in production, on a real pool.
    """

    def test_requests_go_through_the_pool(self, app_env: None) -> None:
        """
        Startup opens the pool and creates the first admin, who logs in and reads their profile
        through connections borrowed from it; shutdown closes it.

        Args:
            app_env (None): The lifespan's environment fixture.
        """
        with TestClient(app) as client:
            login: Response = client.post(
                "/auth/token", data={"username": "admin@example.com", "password": ADMIN_PASSWORD}
            )

            assert login.status_code == 200

            me: Response = client.get(
                "/users/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"}
            )

            assert me.status_code == 200
            assert me.json()["role"] == "admin"

        assert app.state.pool.closed

    def test_first_admin_is_created_once(self, app_env: None, db: Connection[Any]) -> None:
        """
        A second startup (a restart, another replica) finds the admin and creates nothing.

        Args:
            app_env (None): The lifespan's environment fixture.
            db (Connection[Any]): The test database connection fixture.
        """
        for _ in range(2):
            with TestClient(app) as client:
                assert client.get("/health").status_code == 200

        assert db.execute("SELECT COUNT(1) FROM users WHERE role = 'admin'").fetchone() == (1,)

    def test_without_admin_variables(
        self, app_env: None, db: Connection[Any], monkeypatch: MonkeyPatch
    ) -> None:
        """
        With no ADMIN_* set, startup creates nobody, and shutdown has no breach client to close.

        Args:
            app_env (None): The lifespan's environment fixture.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        for name in ("ADMIN_NAME", "ADMIN_EMAIL", "ADMIN_PASSWORD"):
            monkeypatch.delenv(name)

        with TestClient(app) as client:
            assert client.get("/health").status_code == 200

        assert db.execute("SELECT COUNT(1) FROM users").fetchone() == (0,)
        assert get_pwned_passwords_client.cache_info().currsize == 0

    def test_existing_admin_wins(
        self, app_env: None, db: Connection[Any], service: UserService
    ) -> None:
        """
        When an admin exists already, ADMIN_* are ignored: no second admin, even with another
        email.

        Args:
            app_env (None): The lifespan's environment fixture.
            db (Connection[Any]): The test database connection fixture.
            service (UserService): User service fixture.
        """
        service.create_admin(
            UserCreate(name="Bruno Chefe", email="boss@example.com", password=ADMIN_PASSWORD)
        )

        with TestClient(app):
            pass

        assert db.execute("SELECT email FROM users").fetchall() == [("boss@example.com",)]

    def test_email_taken_by_a_user(
        self, app_env: None, db: Connection[Any], service: UserService
    ) -> None:
        """
        When ADMIN_EMAIL belongs to a plain user, startup goes on without creating or promoting
        anyone, and the log says there is still no admin.

        Args:
            app_env (None): The lifespan's environment fixture.
            db (Connection[Any]): The test database connection fixture.
            service (UserService): User service fixture.
        """
        service.create_user(
            UserCreate(
                name="Ana Admin", email="admin@example.com", password=USER_PASSWORD, role=Role.USER
            )
        )

        messages: list[str] = []
        sink: int = logger.add(messages.append, level="WARNING", format="{message}")

        try:
            with TestClient(app) as client:
                assert client.get("/health").status_code == 200
        finally:
            logger.remove(sink)

        assert any("No admin exists" in message for message in messages)
        assert db.execute("SELECT role FROM users").fetchall() == [("user",)]

    def test_a_pending_admin_is_no_admin(
        self, app_env: None, db: Connection[Any], monkeypatch: MonkeyPatch, service: UserService
    ) -> None:
        """
        An admin who has yet to set a password cannot log in, so the first admin is still created.
        When ADMIN_EMAIL is the pending admin's own, startup leaves them alone and logs a warning.

        Args:
            app_env (None): The lifespan's environment fixture.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            service (UserService): User service fixture.
        """
        service.create_user(UserCreate(name="Pia Nunes", email="pia@example.com", role=Role.ADMIN))

        messages: list[str] = []
        sink: int = logger.add(messages.append, level="WARNING", format="{message}")

        try:
            with monkeypatch.context() as patch:
                patch.setenv("ADMIN_EMAIL", "pia@example.com")

                with TestClient(app):
                    pass

            assert any("No admin exists" in message for message in messages)
            assert db.execute("SELECT is_pending FROM users").fetchall() == [(True,)]

            with TestClient(app):
                pass
        finally:
            logger.remove(sink)

        assert len(messages) == 1
        assert service.has_admin()
        assert db.execute("SELECT COUNT(1) FROM users").fetchone() == (2,)

    def test_another_replica_creates_the_admin_first(
        self, app_env: None, db: Connection[Any], monkeypatch: MonkeyPatch, service: UserService
    ) -> None:
        """
        When another replica creates the admin between this one's check and its insert, startup
        goes on, with one admin and no warning.

        Args:
            app_env (None): The lifespan's environment fixture.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            service (UserService): User service fixture.
        """
        service.create_admin(
            UserCreate(name="Ana Admin", email="admin@example.com", password=ADMIN_PASSWORD)
        )

        answers: list[bool] = [False, True]  # before the other replica's insert, then after
        messages: list[str] = []
        sink: int = logger.add(messages.append, level="WARNING", format="{message}")

        monkeypatch.setattr(UserService, "has_admin", lambda _: answers.pop(0))

        try:
            with TestClient(app):
                pass
        finally:
            logger.remove(sink)

        assert answers == []
        assert messages == []
        assert db.execute("SELECT role FROM users").fetchall() == [("admin",)]

    def test_partial_admin_variables(self, app_env: None, monkeypatch: MonkeyPatch) -> None:
        """
        Only some ADMIN_* set stops startup, naming the missing ones; the pool is closed.

        Args:
            app_env (None): The lifespan's environment fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        monkeypatch.delenv("ADMIN_PASSWORD")

        with raises(ConfigurationError, match="missing: ADMIN_PASSWORD"), TestClient(app):
            pass

        assert app.state.pool.closed

    @mark.parametrize(
        ("variable", "value"),
        [
            ("ADMIN_NAME", "Zuleica7"),
            ("ADMIN_EMAIL", "not-an-email"),
            ("ADMIN_PASSWORD", "weakvalue"),
            ("ADMIN_PASSWORD", f"{ADMIN_PASSWORD}\n"),
        ],
    )
    def test_invalid_admin_variables(
        self,
        app_env: None,
        db: Connection[Any],
        monkeypatch: MonkeyPatch,
        variable: str,
        value: str,
    ) -> None:
        """
        An ADMIN_* value that breaks the validation rules stops startup and creates nobody. The
        error names the variable, and the traceback the server logs does not have the value.

        Args:
            app_env (None): The lifespan's environment fixture.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            variable (str): The variable to break.
            value (str): Its invalid value.
        """
        monkeypatch.setenv(variable, value)

        with raises(ConfigurationError, match=f"^{variable}: ") as error, TestClient(app):
            pass

        assert value not in "".join(format_exception(error.value))
        assert app.state.pool.closed
        assert db.execute("SELECT COUNT(1) FROM users").fetchone() == (0,)

    @mark.parametrize(
        ("variable", "value", "message"),
        [
            ("JWT_SECRET_KEY", "short", "JWT_SECRET_KEY"),
            ("BREACHED_PASSWORD_CHECK", "maybe", "BREACHED_PASSWORD_CHECK"),
            ("DATABASE_URL", "sqlite:///users.db", "DATABASE_URL"),
            ("LOG_LEVEL", "verbose", "LOG_LEVEL"),
            ("MAX_LOGIN_ATTEMPTS", "abc", "MAX_LOGIN_ATTEMPTS"),
            ("MAX_LOGIN_ATTEMPTS", "0", "MAX_LOGIN_ATTEMPTS"),
        ],
    )
    def test_bad_settings_stop_startup(
        self, app_env: None, monkeypatch: MonkeyPatch, variable: str, value: str, message: str
    ) -> None:
        """
        A weak key, an unknown breach check mode, a non-PostgreSQL URL, an unknown log level or a
        login limit that is not a positive integer stops startup before any request is served.

        Args:
            app_env (None): The lifespan's environment fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            variable (str): The variable to break.
            value (str): Its invalid value.
            message (str): What the error names.
        """
        monkeypatch.setenv(variable, value)

        with raises(ConfigurationError, match=message), TestClient(app):
            pass

    def test_log_level_is_passed_on(self, app_env: None, monkeypatch: MonkeyPatch) -> None:
        """
        The lifespan sets the logger up with LOG_LEVEL, in any case, normalized to uppercase;
        INFO by default.

        Args:
            app_env (None): The lifespan's environment fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        levels: list[str] = []

        monkeypatch.setattr(main, "setup_logger", lambda level: levels.append(level))
        monkeypatch.delenv("LOG_LEVEL", raising=False)

        with TestClient(app):
            pass

        monkeypatch.setenv("LOG_LEVEL", "warning")

        with TestClient(app):
            pass

        assert levels == ["INFO", "WARNING"]
