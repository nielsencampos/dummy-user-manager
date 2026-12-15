"""
Migration Tests

Tests for the Alembic migrations: a round trip up and down on an empty database, and the
migrated schema against what the repositories and the business rules expect.
"""

from __future__ import annotations

from os import environ
from subprocess import PIPE, STDOUT, Popen
from sys import executable
from typing import Any, Final
from uuid import uuid4

from alembic import command
from alembic.script import ScriptDirectory
from psycopg.errors import CheckViolation, UniqueViolation
from pymysql.err import IntegrityError, OperationalError
from pytest import CaptureFixture, MonkeyPatch, mark, raises

from dummy_user_manager._scripts import migrate
from dummy_user_manager.db import Connection, alembic_config, downgrade, upgrade
from dummy_user_manager.db.engines.mysql import MySQLConnection
from dummy_user_manager.repositories.user_repository import UPDATABLE_COLUMNS

from .conftest import open_connection

TABLES: Final[set[str]] = {
    "alembic_version",
    "users",
    "refresh_tokens",
    "personal_access_tokens",
    "user_invites",
}
EXPECTED_COLUMNS: Final[dict[str, dict[str, tuple[str, str]]]] = {
    "users": {
        "id": ("uuid", "NO"),
        "name": ("text", "NO"),
        "email": ("text", "NO"),
        "password": ("text", "NO"),
        "role": ("text", "NO"),
        "is_active": ("boolean", "NO"),
        "is_blocked": ("boolean", "NO"),
        "is_pending": ("boolean", "NO"),
        "failed_login_attempts": ("integer", "NO"),
        "created_at": ("timestamp with time zone", "NO"),
        "updated_at": ("timestamp with time zone", "NO"),
    },
    "refresh_tokens": {
        "token_hash": ("text", "NO"),
        "user_id": ("uuid", "NO"),
        "expires_at": ("timestamp with time zone", "NO"),
        "revoked_at": ("timestamp with time zone", "YES"),
        "created_at": ("timestamp with time zone", "NO"),
    },
    "personal_access_tokens": {
        "id": ("uuid", "NO"),
        "user_id": ("uuid", "NO"),
        "name": ("text", "NO"),
        "token_hash": ("text", "NO"),
        "scope": ("text", "NO"),
        "expires_at": ("timestamp with time zone", "NO"),
        "last_used_at": ("timestamp with time zone", "YES"),
        "revoked_at": ("timestamp with time zone", "YES"),
        "created_at": ("timestamp with time zone", "NO"),
    },
    "user_invites": {
        "user_id": ("uuid", "NO"),
        "invite_hash": ("text", "NO"),
        "expires_at": ("timestamp with time zone", "NO"),
        "created_at": ("timestamp with time zone", "NO"),
    },
}


# MySQL's type for each of PostgreSQL's above.
MYSQL_TYPES: Final[dict[str, str]] = {
    "binary": "uuid",
    "varchar": "text",
    "tinyint": "boolean",
    "int": "integer",
    "datetime": "timestamp with time zone",
}


def current_schema(connection: Connection) -> str:
    """
    Return the SQL for the name of the schema the tables are in.

    Args:
        connection (Connection): A connection to the database.

    Returns:
        str: The function that gives it.
    """
    return "DATABASE()" if isinstance(connection, MySQLConnection) else "CURRENT_SCHEMA()"


def tables(connection: Connection) -> set[str]:
    """
    Return the tables of the database.

    Args:
        connection (Connection): A connection to the database.

    Returns:
        set[str]: The table names.
    """
    rows: list[tuple[Any, ...]] = connection.execute(
        "SELECT table_name FROM information_schema.tables "
        f"WHERE table_schema = {current_schema(connection)}"
    ).fetchall()

    return {row[0] for row in rows}


def columns(connection: Connection, table: str) -> dict[str, tuple[str, str]]:
    """
    Return the columns of a table with their type and nullability.

    Args:
        connection (Connection): A connection to the database.
        table (str): The table name.

    Returns:
        dict[str, tuple[str, str]]: Column name to (data_type, is_nullable), with PostgreSQL's names
            for the types.
    """
    rows: list[tuple[Any, ...]] = connection.execute(
        "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
        f"WHERE table_schema = {current_schema(connection)} AND table_name = %s",
        [table],
    ).fetchall()

    return {row[0]: (MYSQL_TYPES.get(str(row[1]), str(row[1])), row[2]) for row in rows}


class TestRevisions:
    """
    Tests for the revision history itself.
    """

    def test_single_head(self, database_url: str) -> None:
        """
        The history is linear: one head, so `upgrade head` is never ambiguous.

        Args:
            database_url (str): The session's database URL (only to build the config).
        """
        script: ScriptDirectory = ScriptDirectory.from_config(alembic_config(database_url))

        assert len(script.get_heads()) == 1


class TestRoundTrip:
    """
    Tests for upgrade and downgrade on an empty database.
    """

    def test_upgrade_downgrade_upgrade(self, empty_database_url: str) -> None:
        """
        Upgrading creates every table, downgrading to base drops them, and upgrading again
        works: every revision's downgrade undoes its upgrade.

        Args:
            empty_database_url (str): A new database with no schema.
        """
        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES

        downgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == {"alembic_version"}
            assert connection.execute("SELECT COUNT(1) FROM alembic_version").fetchone() == (0,)

        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES

    def test_concurrent_upgrades(self, empty_database_url: str) -> None:
        """
        Three `migrate` processes at once on an empty database (replicas' init containers) all
        succeed: the advisory lock makes the others wait and find the schema at head.

        Args:
            empty_database_url (str): A new database with no schema.
        """
        processes: list[Popen[bytes]] = [
            Popen(
                [executable, "-m", "dummy_user_manager._scripts.migrate"],
                env={**environ, "DATABASE_URL": empty_database_url},
                stdout=PIPE,
                stderr=STDOUT,
            )
            for _ in range(3)
        ]
        outputs: list[bytes] = [process.communicate(timeout=60)[0] for process in processes]

        assert [process.returncode for process in processes] == [0, 0, 0], outputs

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES

    @mark.only_on("postgresql")
    def test_concurrent_upgrades_whatever_the_default_isolation(
        self, empty_database_url: str
    ) -> None:
        """
        The same on a database whose transactions are REPEATABLE READ by default: the processes that
        waited for the lock must see the schema as it is now, not as it was before the wait.

        Args:
            empty_database_url (str): A new database with no schema.
        """
        with open_connection(empty_database_url) as connection:
            name: str = connection.execute("SELECT current_database()").fetchone()[0]

            connection.execute(
                f"ALTER DATABASE {name} SET default_transaction_isolation = 'repeatable read'"
            )

        self.test_concurrent_upgrades(empty_database_url)

    def test_upgrade_is_idempotent(self, empty_database_url: str) -> None:
        """
        Running the migrations on an up-to-date database changes nothing (every deploy runs
        them).

        Args:
            empty_database_url (str): A new database with no schema.
        """
        upgrade(empty_database_url)
        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES

    def test_later_revisions_only_add(self, empty_database_url: str) -> None:
        """
        Upgrading a 3.x database keeps its users and its columns as they were, since 3.x pods still
        run on it during a rolling update: a new column has a default, which makes their users not
        pending. Downgrading gives the 3.x schema back.

        Args:
            empty_database_url (str): A new database with no schema.
        """
        old: list[str] = ["users", "refresh_tokens"]

        command.upgrade(alembic_config(empty_database_url), "0001")

        with open_connection(empty_database_url) as connection:
            before: list[dict[str, tuple[str, str]]] = [columns(connection, t) for t in old]
            connection.execute(
                "INSERT INTO users (id, name, email, password) "
                "VALUES (%s, 'Ana Lima', 'a@b.com', 'hash')",
                [uuid4()],
            )

        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            after: list[dict[str, tuple[str, str]]] = [columns(connection, t) for t in old]

            assert after[0].pop("is_pending") == ("boolean", "NO")
            assert after == before

            connection.execute(
                "INSERT INTO users (id, name, email, password) "
                "VALUES (%s, 'Bia Lima', 'b@b.com', 'hash')",
                [uuid4()],
            )

            assert connection.execute(
                "SELECT email, is_pending FROM users ORDER BY email"
            ).fetchall() == [("a@b.com", False), ("b@b.com", False)]

        command.downgrade(alembic_config(empty_database_url), "0001")

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES - {"personal_access_tokens", "user_invites"}
            assert [columns(connection, t) for t in old] == before
            assert connection.execute("SELECT COUNT(1) FROM users").fetchone() == (2,)


class TestSchema:
    """
    Tests for the migrated schema, against what the repositories expect.
    """

    def test_columns(self, db: Connection) -> None:
        """
        Every table has exactly the columns, types and nullability the repositories use.

        Args:
            db (Connection): The test database connection fixture.
        """
        for table, expected in EXPECTED_COLUMNS.items():
            assert columns(db, table) == expected

    def test_updatable_columns_exist(self, db: Connection) -> None:
        """
        Every column UserRepository.update may set is a column of users.

        Args:
            db (Connection): The test database connection fixture.
        """
        assert set(UPDATABLE_COLUMNS) <= set(columns(db, "users"))

    def test_email_is_unique_case_insensitively(self, db: Connection) -> None:
        """
        The unique index on users is on lower(email).

        Args:
            db (Connection): The test database connection fixture.
        """
        query: str = (
            "INSERT INTO users (id, name, email, password) VALUES (%s, 'Ana Lima', %s, 'hash')"
        )

        db.execute(query, [uuid4(), "ana@example.com"])
        db.execute(query, [uuid4(), "aná@example.com"])  # another letter, another email

        with raises((UniqueViolation, IntegrityError), match="users_email_key"):
            db.execute(query, [uuid4(), "Ana@Example.com"])

    def test_role_is_checked(self, db: Connection) -> None:
        """
        The database refuses a role other than admin and user.

        Args:
            db (Connection): The test database connection fixture.
        """
        with raises((CheckViolation, OperationalError), match="check"):
            db.execute(
                "INSERT INTO users (id, name, email, password, role) VALUES (%s, %s, %s, %s, %s)",
                [uuid4(), "Root User", "root@example.com", "pw", "root"],
            )

    def test_token_scope_is_checked(self, db: Connection) -> None:
        """
        The database refuses a scope the API does not know.

        Args:
            db (Connection): The test database connection fixture.
        """
        with raises((CheckViolation, OperationalError), match="check"):
            db.execute(
                "INSERT INTO personal_access_tokens "
                "(id, user_id, name, token_hash, scope, expires_at) "
                "VALUES (%s, %s, 'CI', 'hash', 'admin', now())",
                [uuid4(), uuid4()],
            )

    @mark.parametrize("table", ["refresh_tokens", "personal_access_tokens", "user_invites"])
    def test_tokens_cascade_from_users(self, db: Connection, table: str) -> None:
        """
        Each table of tokens or invites references users with ON DELETE CASCADE.

        Args:
            db (Connection): The test database connection fixture.
            table (str): The table of tokens.
        """
        row: tuple[Any, ...] | None = db.execute(
            "SELECT r.delete_rule, u.column_name FROM information_schema.referential_constraints r "
            "JOIN information_schema.key_column_usage u "
            "ON u.constraint_name = r.constraint_name "
            "AND u.constraint_schema = r.constraint_schema "
            f"WHERE r.constraint_schema = {current_schema(db)} AND u.table_name = %s",
            [table],
        ).fetchone()

        assert row == ("CASCADE", "user_id")


class TestCommandLine:
    """
    Tests for the `uv run migrate` entry point.
    """

    def test_migrates_database_url(
        self, empty_database_url: str, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        The command migrates the database DATABASE_URL points to.

        Args:
            empty_database_url (str): A new database with no schema.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("DATABASE_URL", empty_database_url)

        migrate.main()

        assert "up to date" in capsys.readouterr().out

        with open_connection(empty_database_url) as connection:
            assert "users" in tables(connection)

    def test_without_database_url(
        self, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        Without DATABASE_URL the command exits with an error that says what to set.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.delenv("DATABASE_URL", raising=False)

        with raises(SystemExit):
            migrate.main()

        assert "DATABASE_URL is not set" in capsys.readouterr().err
