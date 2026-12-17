"""
Migration Tests

Tests for the Alembic migrations: a round trip up and down on an empty database, and the
migrated schema against what the repositories and the business rules expect.
"""

from __future__ import annotations

import re
from os import environ
from subprocess import PIPE, STDOUT, Popen
from sys import executable
from time import monotonic
from typing import Any, Final
from uuid import uuid4

from alembic import command, op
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


def comments(connection: Connection) -> dict[str, str | None]:
    """
    Return the comment of every table of the application and of every column.

    Args:
        connection (Connection): A connection to the database.

    Returns:
        dict[str, str | None]: `table` or `table.column` to its comment, None or empty without one.
    """
    if isinstance(connection, MySQLConnection):
        query: str = (
            "SELECT table_name, table_comment FROM information_schema.tables "
            "WHERE table_schema = DATABASE() "
            "UNION ALL SELECT CONCAT(table_name, '.', column_name), column_comment "
            "FROM information_schema.columns WHERE table_schema = DATABASE()"
        )
    else:
        query = (
            "SELECT relname, obj_description(oid, 'pg_class') FROM pg_class "
            "WHERE relnamespace = 'public'::regnamespace AND relkind = 'r' "
            "UNION ALL SELECT attrelid::regclass || '.' || attname, "
            "col_description(attrelid, attnum) FROM pg_attribute JOIN pg_class ON oid = attrelid "
            "WHERE relnamespace = 'public'::regnamespace AND relkind = 'r' "
            "AND attnum > 0 AND NOT attisdropped"
        )

    return {
        name: comment
        for name, comment in connection.execute(query).fetchall()
        if not name.startswith("alembic_version")
    }


def catalog(connection: Connection) -> dict[str, list[tuple[Any, ...]]]:
    """
    Return all that the database says about the tables, without the comments: types, sizes,
    collations, defaults, NULL, extras, positions, indexes, keys, foreign keys and checks.

    Args:
        connection (Connection): A connection to the database.

    Returns:
        dict[str, list[tuple[Any, ...]]]: What is described to its rows, in a fixed order.
    """
    found: dict[str, list[tuple[Any, ...]]] = {}

    if not isinstance(connection, MySQLConnection):
        for query in (
            "SELECT * FROM information_schema.columns WHERE table_schema = 'public'",
            "SELECT * FROM pg_indexes WHERE schemaname = 'public'",
            "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) "
            "FROM pg_constraint WHERE connamespace = 'public'::regnamespace",
        ):
            found[query] = sorted(connection.execute(query).fetchall(), key=repr)

        return found

    for view, schema in (
        ("COLUMNS", "table_schema"),
        ("STATISTICS", "table_schema"),
        ("TABLE_CONSTRAINTS", "table_schema"),
        ("KEY_COLUMN_USAGE", "table_schema"),
        ("REFERENTIAL_CONSTRAINTS", "constraint_schema"),
        ("CHECK_CONSTRAINTS", "constraint_schema"),
    ):
        names: list[str] = sorted(
            row[0]
            for row in connection.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'information_schema' AND table_name = %s",
                [view],
            ).fetchall()
            # The second is an estimate of how many values an index has.
            if row[0].upper() not in {"COLUMN_COMMENT", "CARDINALITY"}
        )
        rows: list[tuple[Any, ...]] = connection.execute(
            f"SELECT {', '.join(names)} FROM information_schema.{view} WHERE {schema} = DATABASE()"
        ).fetchall()
        found[view] = sorted(rows, key=repr)

    # What MySQL itself would write to make each table again, table options included.
    found["create"] = [
        (re.sub(r" COMMENT[ =]'[^']*'", "", row[1]),)
        for table in sorted(tables(connection))
        for row in connection.execute(f"SHOW CREATE TABLE {table}").fetchall()
    ]

    return found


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


class TestComments:
    """
    Tests for the comments of revision 0004.
    """

    def test_every_table_and_column(self, db: Connection) -> None:
        """
        Nothing is without a comment, so a migration that adds a column explains it too. A table's
        has the mark and more.

        Args:
            db (Connection): The test database connection fixture.
        """
        found: dict[str, str | None] = comments(db)
        names: set[str] = {
            f"{table}.{column}" for table, columns in EXPECTED_COLUMNS.items() for column in columns
        }

        assert set(found) == names | set(EXPECTED_COLUMNS)
        assert [name for name, comment in found.items() if not comment] == []

        for table in EXPECTED_COLUMNS:
            assert re.match(r"dummy-user-manager: \w", found[table] or "")

    def test_the_same_on_both_engines(self, postgresql_url: str, mysql_url: str) -> None:
        """
        Both databases say the same.

        Args:
            postgresql_url (str): A migrated PostgreSQL database.
            mysql_url (str): A migrated MySQL database.
        """
        with open_connection(postgresql_url) as one, open_connection(mysql_url) as other:
            assert comments(one) == comments(other)

    def test_nothing_else_changes(self, empty_database_url: str) -> None:
        """
        Adding the comments, adding them again and removing them change only the comments, with rows
        in the tables. On MySQL each column is defined again, so anything could be lost.

        Args:
            empty_database_url (str): A new database with no schema.
        """
        command.upgrade(alembic_config(empty_database_url), "0003")

        with open_connection(empty_database_url) as connection:
            connection.execute(
                "INSERT INTO users (id, name, email, password, role, is_pending) "
                "VALUES (%s, 'Ana Lima', 'a@b.com', 'hash', 'admin', TRUE)",
                [uuid4()],
            )

            before: dict[str, list[tuple[Any, ...]]] = catalog(connection)
            old: dict[str, str | None] = comments(connection)
            row: list[tuple[Any, ...]] = connection.execute("SELECT * FROM users").fetchall()

        assert all(before.values())

        command.upgrade(alembic_config(empty_database_url), "0004")

        with open_connection(empty_database_url) as connection:
            new: dict[str, str | None] = comments(connection)

            assert catalog(connection) == before
            assert all(new.values())

            connection.execute("UPDATE alembic_version SET version_num = '0003'")

        command.upgrade(alembic_config(empty_database_url), "0004")

        with open_connection(empty_database_url) as connection:
            assert catalog(connection) == before
            assert comments(connection) == new

        command.downgrade(alembic_config(empty_database_url), "0003")

        with open_connection(empty_database_url) as connection:
            assert catalog(connection) == before
            assert comments(connection) == old
            assert connection.execute("SELECT * FROM users").fetchall() == row

    @mark.parametrize("done", range(8))
    def test_interrupted(
        self, empty_database_url: str, monkeypatch: MonkeyPatch, done: int
    ) -> None:
        """
        A run that stops after any of its statements is finished by the next one, up and down. On
        PostgreSQL it leaves nothing behind.

        Args:
            empty_database_url (str): A new database with no schema.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            done (int): How many statements work (on MySQL, 0004 has 8).
        """
        real: Any = op.execute
        ran: list[str] = []

        def stop(statement: str) -> None:
            """
            Run a statement, or fail when enough of them ran.

            Args:
                statement (str): The SQL.

            Raises:
                RuntimeError: On the one after the last.
            """
            if len(ran) == done:
                raise RuntimeError("lost power")

            real(statement)
            ran.append(statement)

        command.upgrade(alembic_config(empty_database_url), "0003")

        with open_connection(empty_database_url) as connection:
            before: dict[str, list[tuple[Any, ...]]] = catalog(connection)
            old: dict[str, str | None] = comments(connection)

        with monkeypatch.context() as patch, raises(RuntimeError, match="lost power"):
            patch.setattr(op, "execute", stop)
            upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert catalog(connection) == before
            halfway: bool = isinstance(connection, MySQLConnection) and done > 0
            assert (comments(connection) != old) == halfway

        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            assert catalog(connection) == before
            assert all(comments(connection).values())

        ran.clear()

        with monkeypatch.context() as patch, raises(RuntimeError, match="lost power"):
            patch.setattr(op, "execute", stop)
            command.downgrade(alembic_config(empty_database_url), "0003")

        command.downgrade(alembic_config(empty_database_url), "0003")

        with open_connection(empty_database_url) as connection:
            assert catalog(connection) == before
            assert comments(connection) == old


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

    def test_database_of_a_newer_version(
        self, empty_database_url: str, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        On a database that a newer version migrated, as after going back to an old image, the
        command ends in one line that says it, with no traceback.

        Args:
            empty_database_url (str): A new database with no schema.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("DATABASE_URL", empty_database_url)
        upgrade(empty_database_url)

        with open_connection(empty_database_url) as connection:
            connection.execute("UPDATE alembic_version SET version_num = '9999'")

        with raises(SystemExit) as exit_info:
            migrate.main()

        error: str = capsys.readouterr().err

        assert exit_info.value.code == 1
        assert error.startswith("  ✗ Can't locate revision identified by '9999': this version ")
        assert error.count("\n") == 1

    def test_gives_up_on_a_table_in_use(
        self, empty_database_url: str, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        A transaction that somebody left open does not hold the migrations, and the API behind them,
        for a year (MySQL's default) or forever (PostgreSQL's). The error says what to look for, and
        the next run finishes the work.

        Args:
            empty_database_url (str): A new database with no schema.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("DATABASE_URL", empty_database_url)
        monkeypatch.setattr("dummy_user_manager.db.migrate.LOCK_WAIT_SECONDS", 1)
        upgrade(empty_database_url, "0001")

        with open_connection(empty_database_url) as forgotten, forgotten.transaction():
            forgotten.execute("SELECT COUNT(1) FROM users").fetchall()

            started: float = monotonic()

            with raises(SystemExit) as exit_info:
                migrate.main()

            assert exit_info.value.code == 1
            assert monotonic() - started < 10

        assert capsys.readouterr().err == (
            "  ✗ A table was still in use after 1 seconds: another connection has a transaction "
            "open on it, such as a database client that somebody left open or a backup. End it and "
            "run the migrations again.\n"
        )

        migrate.main()

        with open_connection(empty_database_url) as connection:
            assert tables(connection) == TABLES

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
