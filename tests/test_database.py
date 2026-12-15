"""
Database Wiring Tests

Tests for DATABASE_URL, the scripts' connection helpers, and the application lifespan on a real
pool: startup opens it, requests borrow from it, the first admin is created through it, and
shutdown closes it.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from psycopg import Connection, OperationalError
from pytest import MonkeyPatch, fixture, raises

from dummy_user_manager import main
from dummy_user_manager.api.dependencies import get_auth_settings, get_breach_check_mode
from dummy_user_manager.core import ConfigurationError, load_database_url
from dummy_user_manager.db import wait_for_database
from dummy_user_manager.main import app

from .conftest import ADMIN_PASSWORD, TEST_SETTINGS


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
