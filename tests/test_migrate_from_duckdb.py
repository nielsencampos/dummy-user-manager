"""
DuckDB Migration Tests

Tests for `uv run migrate-from-duckdb`: a 2.x DuckDB file (and a 1.x one) copied into the test
PostgreSQL, ids, password hashes and refresh tokens kept, run twice without duplicating
anything.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any, Final

from bcrypt import gensalt, hashpw
from duckdb import DuckDBPyConnection
from duckdb import connect as duckdb_connect
from psycopg import Connection, connect
from pytest import CaptureFixture, MonkeyPatch, mark, raises

from dummy_user_manager._scripts import migrate_from_duckdb
from dummy_user_manager._scripts.migrate_from_duckdb import CopyResult, copy_from_duckdb
from dummy_user_manager.core import ConfigurationError, InvalidTokenError
from dummy_user_manager.schemas import UserResponse
from dummy_user_manager.services import AuthService, TokenService, UserService

from .conftest import ADMIN_PASSWORD, TEST_SETTINGS, USER_PASSWORD

# The 2.x schema, as dummy_user_manager.db created it on DuckDB.
DUCKDB_V2_SCHEMA: Final[tuple[str, ...]] = (
    """
    CREATE TABLE users (
        id                    VARCHAR   PRIMARY KEY,
        name                  VARCHAR   NOT NULL,
        email                 VARCHAR   NOT NULL UNIQUE,
        password              VARCHAR   NOT NULL,
        role                  VARCHAR   NOT NULL DEFAULT 'user',
        is_active             BOOLEAN   NOT NULL DEFAULT TRUE,
        is_blocked            BOOLEAN   NOT NULL DEFAULT FALSE,
        failed_login_attempts INTEGER   NOT NULL DEFAULT 0,
        created_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
        updated_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE refresh_tokens (
        token_hash VARCHAR   PRIMARY KEY,
        user_id    VARCHAR   NOT NULL,
        expires_at TIMESTAMP NOT NULL,
        revoked_at TIMESTAMP,
        created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
    )
    """,
)

# The 1.x users table: no role, no refresh_tokens.
DUCKDB_V1_SCHEMA: Final[str] = """
CREATE TABLE users (
    id                    VARCHAR   PRIMARY KEY,
    name                  VARCHAR   NOT NULL,
    email                 VARCHAR   NOT NULL UNIQUE,
    password              VARCHAR   NOT NULL,
    is_active             BOOLEAN   NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN   NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER   NOT NULL DEFAULT 0,
    created_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at            TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
)
"""

ADMIN_ID: Final[str] = "6f1c2a52-8a43-4c4e-9a7e-0d9b2c7d1a01"
USER_ID: Final[str] = "0b6f3f10-3c1e-4a51-8f0e-5c2d7e9a4b02"
GONE_ID: Final[str] = "9d8c7b6a-5f4e-4d3c-8b2a-1f0e9d8c7b03"
CREATED: Final[datetime] = datetime(2025, 6, 1, 9, 30, 0)
EXPIRES: Final[datetime] = datetime(2099, 1, 1, 0, 0, 0)
LIVE_TOKEN: Final[str] = "live-refresh-token-from-duckdb"


def _hash(password: str) -> str:
    """
    Return a bcrypt hash, as 2.x stored it.

    Args:
        password (str): The plain-text password.

    Returns:
        str: The hash.
    """
    return hashpw(password.encode(), gensalt(rounds=4)).decode()


def make_v2_file(path: Path) -> None:
    """
    Write a 2.x DuckDB file: an admin and a blocked user, a live token, a revoked one, and an
    orphan token whose user was deleted (DuckDB had no foreign key).

    Args:
        path (Path): Where to write the file.
    """
    connection: DuckDBPyConnection = duckdb_connect(str(path))

    for statement in DUCKDB_V2_SCHEMA:
        connection.execute(statement)

    connection.executemany(
        "INSERT INTO users VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            [ADMIN_ID, "Ana Admin", "admin@example.com", _hash(ADMIN_PASSWORD), "admin"]
            + [True, False, 0, CREATED, CREATED],
            [USER_ID, "Bia Souza", "bia@example.com", _hash(USER_PASSWORD), "user"]
            + [True, True, 5, CREATED, CREATED + timedelta(days=1)],
        ],
    )
    connection.executemany(
        "INSERT INTO refresh_tokens VALUES (?, ?, ?, ?, ?)",
        [
            [sha256(LIVE_TOKEN.encode()).hexdigest(), ADMIN_ID, EXPIRES, None, CREATED],
            ["revoked-hash", ADMIN_ID, EXPIRES, CREATED, CREATED],
            ["orphan-hash", GONE_ID, EXPIRES, None, CREATED],
        ],
    )
    connection.close()


def copy(path: Path, target: Connection[Any]) -> CopyResult:
    """
    Copy a DuckDB file into PostgreSQL, the file opened read-only as the script opens it.

    Args:
        path (Path): The DuckDB file.
        target (Connection[Any]): The PostgreSQL connection.

    Returns:
        CopyResult: What the copy did.
    """
    source: DuckDBPyConnection = duckdb_connect(str(path), read_only=True)

    try:
        return copy_from_duckdb(source, target)
    finally:
        source.close()


@mark.only_on("postgresql")
class TestCopy:
    """
    Tests for copy_from_duckdb.
    """

    def test_copies_users_and_tokens(self, tmp_path: Path, db: Connection[Any]) -> None:
        """
        Both users and the tokens of existing users are copied; the orphan token is not.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            db (Connection[Any]): The test database connection fixture.
        """
        make_v2_file(tmp_path / "users.duckdb")

        result: CopyResult = copy(tmp_path / "users.duckdb", db)

        assert result == CopyResult(
            users_copied=2, users_skipped=0, tokens_copied=2, tokens_skipped=1
        )

    def test_state_and_timestamps_are_kept(
        self, tmp_path: Path, db: Connection[Any], service: UserService
    ) -> None:
        """
        Ids, roles, the lockout state and the timestamps (read as UTC) arrive unchanged.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            db (Connection[Any]): The test database connection fixture.
            service (UserService): User service fixture.
        """
        make_v2_file(tmp_path / "users.duckdb")
        copy(tmp_path / "users.duckdb", db)

        admin: UserResponse = service.get_user(ADMIN_ID)
        blocked: dict[str, Any] = service.repository.get_by_id(USER_ID)

        assert admin.role == "admin"
        assert admin.created_at == CREATED.replace(tzinfo=UTC)
        assert blocked["is_blocked"] is True
        assert blocked["failed_login_attempts"] == 5
        assert blocked["updated_at"] == (CREATED + timedelta(days=1)).replace(tzinfo=UTC)

    def test_users_log_in_and_tokens_work(
        self, tmp_path: Path, db: Connection[Any], auth_service: AuthService
    ) -> None:
        """
        The password hashes and the token hashes survive the copy: the admin logs in with the
        same password, and the refresh token issued by 2.x still refreshes once.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            db (Connection[Any]): The test database connection fixture.
            auth_service (AuthService): Auth service fixture.
        """
        make_v2_file(tmp_path / "users.duckdb")
        copy(tmp_path / "users.duckdb", db)

        assert auth_service.login("admin@example.com", ADMIN_PASSWORD).access_token

        tokens: TokenService = TokenService(TEST_SETTINGS, auth_service.tokens.repository)

        assert tokens.rotate_refresh_token(LIVE_TOKEN, auth_service.users.get_user).access_token

        with raises(InvalidTokenError):
            tokens.rotate_refresh_token(LIVE_TOKEN, auth_service.users.get_user)

    def test_second_run_copies_nothing(self, tmp_path: Path, db: Connection[Any]) -> None:
        """
        Running it again skips everything already there: no duplicate, no error.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            db (Connection[Any]): The test database connection fixture.
        """
        make_v2_file(tmp_path / "users.duckdb")
        copy(tmp_path / "users.duckdb", db)

        result: CopyResult = copy(tmp_path / "users.duckdb", db)

        assert result == CopyResult(
            users_copied=0, users_skipped=2, tokens_copied=0, tokens_skipped=3
        )
        assert db.execute("SELECT COUNT(1) FROM users").fetchone() == (2,)

    def test_existing_email_is_skipped(
        self, tmp_path: Path, db: Connection[Any], service: UserService, admin: UserResponse
    ) -> None:
        """
        A DuckDB user whose email already exists in PostgreSQL (under another id) is skipped,
        and so are their tokens; the PostgreSQL user is left as it is.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            db (Connection[Any]): The test database connection fixture.
            service (UserService): User service fixture.
            admin (UserResponse): An admin already in PostgreSQL, as admin@example.com.
        """
        make_v2_file(tmp_path / "users.duckdb")

        result: CopyResult = copy(tmp_path / "users.duckdb", db)

        assert result == CopyResult(
            users_copied=1, users_skipped=1, tokens_copied=0, tokens_skipped=3
        )
        assert service.repository.get_by_email("admin@example.com")["id"] == admin.id

    def test_v1_file(self, tmp_path: Path, db: Connection[Any], service: UserService) -> None:
        """
        A 1.x file, with no role column and no refresh_tokens table, copies its users with the
        user role.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            db (Connection[Any]): The test database connection fixture.
            service (UserService): User service fixture.
        """
        connection: DuckDBPyConnection = duckdb_connect(str(tmp_path / "v1.duckdb"))
        connection.execute(DUCKDB_V1_SCHEMA)
        connection.execute(
            "INSERT INTO users (id, name, email, password) VALUES (?, ?, ?, ?)",
            [USER_ID, "Bia Souza", "bia@example.com", _hash(USER_PASSWORD)],
        )
        connection.close()

        result: CopyResult = copy(tmp_path / "v1.duckdb", db)

        assert result == CopyResult(
            users_copied=1, users_skipped=0, tokens_copied=0, tokens_skipped=0
        )
        assert service.get_user(USER_ID).role == "user"

    def test_refuses_an_unmigrated_database(self, tmp_path: Path, empty_database_url: str) -> None:
        """
        Without `uv run migrate` first, nothing is copied and the message says what to run.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            empty_database_url (str): A new database with no schema.
        """
        make_v2_file(tmp_path / "users.duckdb")

        with connect(empty_database_url, autocommit=True) as target:
            with raises(ConfigurationError, match="uv run migrate"):
                copy(tmp_path / "users.duckdb", target)


class TestCommandLine:
    """
    Tests for the migrate-from-duckdb entry point.
    """

    def test_refuses_mysql(
        self, tmp_path: Path, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        On a MySQL DATABASE_URL it says that it only copies into PostgreSQL, and does not connect.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        path: Path = tmp_path / "users.duckdb"

        make_v2_file(path)
        monkeypatch.setenv("DATABASE_URL", "mysql://nobody:s3cret@127.0.0.1:1/none")
        monkeypatch.setattr("sys.argv", ["migrate-from-duckdb", str(path)])

        with raises(SystemExit) as exit_info:
            migrate_from_duckdb.main()

        err: str = capsys.readouterr().err

        assert exit_info.value.code == 1
        assert "PostgreSQL only" in err
        assert "s3cret" not in err

    @mark.only_on("postgresql")
    def test_copies_the_file_given(
        self,
        tmp_path: Path,
        db: Connection[Any],
        database_url: str,
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        The command copies the file named on the command line into DATABASE_URL and reports
        the counts.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            db (Connection[Any]): The test database connection fixture (for its cleanup).
            database_url (str): The session's database URL.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        make_v2_file(tmp_path / "users.duckdb")
        monkeypatch.setenv("DATABASE_URL", database_url)
        monkeypatch.setattr("sys.argv", ["migrate-from-duckdb", str(tmp_path / "users.duckdb")])

        migrate_from_duckdb.main()

        assert "Users: 2 copied, 0 already there." in capsys.readouterr().out

    def test_missing_file(
        self, tmp_path: Path, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        A path with no file exits with an error before connecting anywhere.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setattr("sys.argv", ["migrate-from-duckdb", str(tmp_path / "none.duckdb")])

        with raises(SystemExit):
            migrate_from_duckdb.main()

        assert "No DuckDB file" in capsys.readouterr().err

    def test_unreachable_database(
        self, tmp_path: Path, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        A database that does not answer is one line on stderr, without the password, and exit 1;
        the DuckDB file is closed.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        make_v2_file(tmp_path / "users.duckdb")
        monkeypatch.setenv("DATABASE_URL", "postgresql://nobody:s3cret@127.0.0.1:1/none")
        monkeypatch.setattr("sys.argv", ["migrate-from-duckdb", str(tmp_path / "users.duckdb")])

        with raises(SystemExit) as exit_info:
            migrate_from_duckdb.main()

        err: str = capsys.readouterr().err

        assert exit_info.value.code == 1
        assert len(err.strip().splitlines()) == 1
        assert "Could not connect to the database" in err
        assert "s3cret" not in err
