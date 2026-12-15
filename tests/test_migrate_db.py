"""
Database Copy Tests

Tests for `uv run migrate-db`, in both directions: the source is the engine the test runs on, and
the destination is a database on the other one.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from datetime import UTC, datetime
from threading import Event, Thread
from typing import Any, Final, LiteralString
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from httpx2 import Response
from psycopg.errors import InsufficientPrivilege
from pytest import CaptureFixture, FixtureRequest, MonkeyPatch, fixture, mark, raises

from dummy_user_manager._scripts import migrate_db
from dummy_user_manager.api.dependencies import get_db
from dummy_user_manager.core import ConfigurationError
from dummy_user_manager.db import (
    DRIVER_ERRORS,
    Connection,
    CopyResult,
    Database,
    Engine,
    copy,
    copy_database,
    engine_for,
    upgrade,
)
from dummy_user_manager.main import app
from dummy_user_manager.schemas import UserResponse

from .conftest import ADMIN_PASSWORD, USER_PASSWORD, scratch_database

ANA: Final[UUID] = UUID("00000000-0000-4000-8000-000000000001")
BIA: Final[UUID] = UUID("7f3c0000-0000-4000-8000-000000000002")
CAU: Final[UUID] = UUID("80000000-0000-4000-8000-000000000003")
PIA: Final[UUID] = UUID("ffffffff-ffff-4fff-bfff-fffffffffff4")
TOKEN: Final[UUID] = UUID("a0000000-0000-4000-8000-000000000005")
OLD_TOKEN: Final[UUID] = UUID("0a000000-0000-4000-8000-000000000006")

PAST: Final[datetime] = datetime(2001, 2, 3, 4, 5, 6, 1, tzinfo=UTC)
CREATED: Final[datetime] = datetime(2026, 1, 2, 3, 4, 5, 123456, tzinfo=UTC)
UPDATED: Final[datetime] = datetime(2026, 10, 25, 0, 30, 0, 999999, tzinfo=UTC)
FUTURE: Final[datetime] = datetime(2099, 12, 31, 23, 59, 59, tzinfo=UTC)

TABLES: Final[tuple[LiteralString, ...]] = (
    "users",
    "refresh_tokens",
    "personal_access_tokens",
    "user_invites",
)


def make_user(user_id: UUID, name: str, email: str, **changes: Any) -> dict[str, Any]:
    """
    Build a row of users.

    Args:
        user_id (UUID): The id.
        name (str): The name.
        email (str): The email.
        **changes (Any): Other columns.

    Returns:
        dict[str, Any]: The row.
    """
    return {
        "id": user_id,
        "name": name,
        "email": email,
        "password": f"$2b$04$hash-of-{email}",
        "role": "user",
        "is_active": True,
        "is_blocked": False,
        "is_pending": False,
        "failed_login_attempts": 0,
        "created_at": CREATED,
        "updated_at": UPDATED,
        **changes,
    }


# One of everything that could get lost: states, nulls, microseconds, and letters of 1 to 4 bytes.
ROWS: Final[tuple[tuple[LiteralString, dict[str, Any]], ...]] = (
    ("users", make_user(ANA, "Ana Admin", "ana@example.com", role="admin")),
    (
        "users",
        make_user(
            BIA,
            "José Ⱥǅ \U00010400 " + "é" * 245,
            "οδος-ß-i̇@bücher.example",
            is_blocked=True,
            failed_login_attempts=5,
        ),
    ),
    ("users", make_user(CAU, "Jose\\ Li'ma %s", "jose%_\\@example.com", is_active=False)),
    ("users", make_user(PIA, "Pia Nunes", "pia@example.com", is_pending=True, created_at=PAST)),
    (
        "refresh_tokens",
        {"token_hash": "f" * 64, "user_id": ANA, "expires_at": FUTURE, "created_at": CREATED},
    ),
    (
        "refresh_tokens",
        {
            "token_hash": "0" * 64,
            "user_id": ANA,
            "expires_at": PAST,
            "revoked_at": UPDATED,
            "created_at": PAST,
        },
    ),
    (
        "refresh_tokens",
        {"token_hash": "9a" * 32, "user_id": BIA, "expires_at": PAST, "created_at": PAST},
    ),
    (
        "personal_access_tokens",
        {
            "id": TOKEN,
            "user_id": ANA,
            "name": "ç🔑" * 50,
            "token_hash": "a" * 64,
            "scope": "read:write",
            "expires_at": FUTURE,
            "last_used_at": UPDATED,
            "created_at": CREATED,
        },
    ),
    (
        "personal_access_tokens",
        {
            "id": OLD_TOKEN,
            "user_id": CAU,
            "name": "old",
            "token_hash": "b" * 64,
            "scope": "read",
            "expires_at": PAST,
            "revoked_at": CREATED,
            "created_at": PAST,
        },
    ),
    (
        "user_invites",
        {"user_id": PIA, "invite_hash": "c" * 64, "expires_at": FUTURE, "created_at": CREATED},
    ),
)
COUNTS: Final[dict[str, int]] = {
    "Users": 4,
    "Refresh tokens": 3,
    "Personal tokens": 2,
    "Invites": 1,
}

REMINDER: Final[str] = (
    "  → Once the API works on the new database, remove SOURCE_DATABASE_URL from .env: it still "
    "has the old database's password."
)

# Another value for each column. An id gets a new one, and an owner becomes BIA.
CHANGES: Final[dict[str, Any]] = {
    "name": "Other",
    "email": "other@example.com",
    "password": "other",
    "role": "admin",
    "is_active": False,
    "is_blocked": True,
    "is_pending": False,
    "failed_login_attempts": 1,
    "created_at": CREATED.replace(microsecond=123457),
    "updated_at": UPDATED.replace(microsecond=999998),
    "token_hash": "d" * 64,
    "invite_hash": "d" * 64,
    "scope": "read",
    "expires_at": FUTURE.replace(microsecond=1),
    "revoked_at": CREATED,
    "last_used_at": None,
    "user_id": BIA,
}


def database_at(url: str) -> Database:
    """
    Build the Database of a URL, which closes each connection, as the script's do.

    Args:
        url (str): The URL.

    Returns:
        Database: The database.
    """
    engine: Engine = engine_for(url)

    return Database(lambda: engine.connect(url), engine)


def insert(database: Database, table: LiteralString, row: dict[str, Any]) -> None:
    """
    Insert a row.

    Args:
        database (Database): The database.
        table (LiteralString): The table.
        row (dict[str, Any]): Its columns and values.
    """
    columns: str = ", ".join(row)
    marks: str = ", ".join(["%s"] * len(row))

    query: Any = f"INSERT INTO {table} ({columns}) VALUES ({marks})"

    database.execute(query, list(row.values()))


def everything(database: Database) -> dict[str, list[dict[str, Any]]]:
    """
    Read every table, each in an order that does not depend on the engine.

    Args:
        database (Database): The database.

    Returns:
        dict[str, list[dict[str, Any]]]: The rows of each table.
    """
    return {
        table: sorted(database.fetch_all(f"SELECT * FROM {table}"), key=lambda row: str(row))
        for table in TABLES
    }


def sorted_columns(tables: dict[str, list[dict[str, Any]]]) -> dict[str, list[Any]]:
    """
    Make rows of two databases comparable, whatever the order of their columns.

    Args:
        tables (dict[str, list[dict[str, Any]]]): What everything() returned.

    Returns:
        dict[str, list[Any]]: The same, with each row as a sorted list of pairs.
    """
    return {
        name: sorted(
            [sorted(row.items()) for row in rows], key=lambda row: [str(pair) for pair in row]
        )
        for name, rows in tables.items()
    }


def snapshot_of(database: Database) -> dict[str, list[Any]]:
    """
    Read the whole database in a form that compares across engines.

    Args:
        database (Database): The database.

    Returns:
        dict[str, list[Any]]: Every row of every table.
    """
    return sorted_columns(everything(database))


def is_empty(database: Database) -> bool:
    """
    Tell whether no table has a row.

    Args:
        database (Database): The database.

    Returns:
        bool: True when all are empty.
    """
    return not any(everything(database).values())


@fixture(scope="session")
def target_url(engine: str, request: FixtureRequest) -> Iterator[str]:
    """
    A migrated database on the engine the test does not run on.

    Args:
        engine (str): The source's engine.
        request (FixtureRequest): pytest's request fixture.

    Yields:
        str: Its URL.
    """
    other: str = "postgresql_url" if engine == "mysql" else "mysql_url"

    with scratch_database(request.getfixturevalue(other)) as url:
        upgrade(url)

        yield url


@fixture()
def target(target_url: str) -> Iterator[Database]:
    """
    The destination, emptied after the test.

    Args:
        target_url (str): The destination's URL.

    Yields:
        Database: The destination.
    """
    database: Database = database_at(target_url)

    yield database

    database.execute("DELETE FROM users")


@fixture()
def source(db: Connection, database_url: str) -> Database:
    """
    The source, with ROWS. The `db` fixture empties it after the test.

    Args:
        db (Connection): The test connection.
        database_url (str): The source's URL.

    Returns:
        Database: The source.
    """
    database: Database = database_at(database_url)

    for table, row in ROWS:
        insert(database, table, row)

    return database


class TestCopy:
    """
    What a copy writes.
    """

    @mark.parametrize("batch_size", [1, 2, 1000])
    def test_every_row_as_it_was(
        self, source: Database, target: Database, monkeypatch: MonkeyPatch, batch_size: int
    ) -> None:
        """
        Every column of every row arrives, whatever the size of a batch, and the source is the same.
        """
        before: dict[str, list[Any]] = snapshot_of(source)

        monkeypatch.setattr(copy, "BATCH_SIZE", batch_size)

        assert copy_database(source, target) == CopyResult(already_there=False, rows=COUNTS)
        assert snapshot_of(target) == before
        assert snapshot_of(source) == before
        assert [len(rows) for rows in before.values()] == list(COUNTS.values())

    def test_values(self, source: Database, target: Database) -> None:
        """
        The destination gives back the very values that were put in the source.
        """
        copy_database(source, target)

        for table, row in ROWS:
            key: LiteralString = "token_hash" if "token_hash" in row else "email"
            key = "invite_hash" if "invite_hash" in row else key
            found: dict[str, Any] | None = target.fetch_one(
                f"SELECT * FROM {table} WHERE {key} = %s", [row[key]]
            )

            assert found is not None
            assert {name: found[name] for name in row} == {
                name: str(value) if isinstance(value, UUID) else value
                for name, value in row.items()
            }

    def test_round_trip(self, source: Database, target: Database) -> None:
        """
        There and back gives identical rows.
        """
        before: dict[str, list[Any]] = snapshot_of(source)

        copy_database(source, target)
        source.execute("DELETE FROM users")
        assert is_empty(source)

        copy_database(target, source)

        assert snapshot_of(source) == before

    def test_no_column_is_left_out(self, db: Connection, database: Database) -> None:
        """
        The copy knows every table and column of the schema, so a new one cannot be forgotten.
        """
        rows: list[dict[str, Any]] = database.fetch_all(
            "SELECT table_name AS t, column_name AS c FROM information_schema.columns "
            f"WHERE table_schema = {database.engine.current_schema} "
            "AND table_name <> 'alembic_version'"
        )

        assert {(row["t"], row["c"]) for row in rows} == {
            (table.name, column) for table in copy.TABLES for column in table.columns
        }

    def test_failure_halfway(
        self, source: Database, target: Database, monkeypatch: MonkeyPatch
    ) -> None:
        """
        A failure in the last table undoes the first ones.
        """
        execute: Callable[..., int] = target.execute
        written: list[str] = []

        def fail_on_the_last(query: LiteralString, parameters: Sequence[Any] = ()) -> int:
            """
            Write until the invites.
            """
            if "user_invites" in query:
                raise OSError("out of luck")

            written.append(query)

            return execute(query, parameters)

        monkeypatch.setattr(target, "execute", fail_on_the_last)

        with raises(OSError):
            copy_database(source, target)

        monkeypatch.undo()
        assert len(written) == 3
        assert is_empty(target)

    def test_a_value_that_changes_on_the_way(
        self, source: Database, target: Database, monkeypatch: MonkeyPatch
    ) -> None:
        """
        What was written is read back before the commit: one wrong value and nothing stays.
        """
        execute: Callable[..., int] = target.execute

        def alter(query: LiteralString, parameters: Sequence[Any] = ()) -> int:
            """
            Write one name wrong.
            """
            return execute(query, ["Ana Admim" if p == "Ana Admin" else p for p in parameters])

        monkeypatch.setattr(target, "execute", alter)

        with raises(ConfigurationError, match="read back are not exactly"):
            copy_database(source, target)

        assert is_empty(target)

    def test_the_source_changes_meanwhile(
        self, source: Database, target: Database, db: Connection, monkeypatch: MonkeyPatch
    ) -> None:
        """
        An API that somebody forgot to stop does not mix two moments in the copy.
        """
        before: dict[str, list[Any]] = snapshot_of(source)
        execute: Callable[..., int] = target.execute

        def write_meanwhile(query: LiteralString, parameters: Sequence[Any] = ()) -> int:
            """
            Change the source, from another connection, right before the first insert.
            """
            if "INTO users" in query:
                db.execute("DELETE FROM user_invites")
                db.execute("UPDATE users SET name = 'Changed Meanwhile'")
                db.execute("UPDATE refresh_tokens SET revoked_at = CURRENT_TIMESTAMP(6)")

            return execute(query, parameters)

        monkeypatch.setattr(target, "execute", write_meanwhile)
        copy_database(source, target)

        assert snapshot_of(target) == before
        assert snapshot_of(source) != before

    def test_the_source_cannot_be_written(self, source: Database) -> None:
        """
        The server itself refuses a write in the transaction that reads the source.
        """
        before: dict[str, list[Any]] = snapshot_of(source)

        with raises(DRIVER_ERRORS), source.snapshot():
            source.execute("DELETE FROM users")

        assert snapshot_of(source) == before


class TestDestinationWithRows:
    """
    A destination that is not empty.
    """

    def test_the_same_rows(
        self, source: Database, target: Database, monkeypatch: MonkeyPatch
    ) -> None:
        """
        A second run finds everything there and writes nothing.
        """
        copy_database(source, target)
        monkeypatch.setattr(target, "execute", None)

        assert copy_database(source, target) == CopyResult(already_there=True, rows=COUNTS)

    def test_both_empty(self, db: Connection, database_url: str, target: Database) -> None:
        """
        Nothing to copy is not an error.
        """
        result: CopyResult = copy_database(database_at(database_url), target)

        assert result.already_there
        assert not any(result.rows.values())

    def test_one_different_value(self, source: Database, target: Database) -> None:
        """
        A difference in any column of any table is a refusal, and the destination stays as it is.
        """
        copy_database(source, target)

        for table in copy.TABLES:
            for column in table.columns:
                if column == "id" and table.name == "users":
                    continue  # its tokens point to it; a user in place of another is tested below

                row: Any = next(
                    row
                    for name, row in reversed(ROWS)
                    if name == table.name and (column == "id" or row.get(column) != CHANGES[column])
                )
                value: Any = uuid4() if column == "id" else CHANGES[column]
                key: LiteralString = next(c for c in table.columns if c != column and c in row)
                changed: int = target.execute(
                    f"UPDATE {table.name} SET {column} = %s WHERE {key} = %s", [value, row[key]]
                )
                assert changed == 1, (table.name, column)

                before: dict[str, list[Any]] = snapshot_of(target)

                with raises(ConfigurationError, match="not exactly the source's"):
                    copy_database(source, target)

                assert snapshot_of(target) == before, (table.name, column)

                target.execute(
                    f"UPDATE {table.name} SET {column} = %s WHERE {key} = %s",
                    [row.get(column), row[key]],
                )
                assert copy_database(source, target).already_there, (table.name, column)

    def test_one_row_more_or_less(self, source: Database, target: Database) -> None:
        """
        Neither part of the rows nor the rows and one more are the same rows.
        """
        copy_database(source, target)
        insert(target, "users", make_user(uuid4(), "One More", "more@example.com"))

        with raises(ConfigurationError, match="not exactly"):
            copy_database(source, target)

        target.execute("DELETE FROM users WHERE email = %s", ["more@example.com"])
        target.execute("DELETE FROM users WHERE id = %s", [CAU])

        with raises(ConfigurationError, match="not exactly"):
            copy_database(source, target)

        # As many users as the source again, but not the same ones.
        insert(target, "users", make_user(uuid4(), "Jose Lima", "jose@example.com"))

        with raises(ConfigurationError, match="not exactly"):
            copy_database(source, target)

    def test_a_first_admin_is_enough_to_refuse(self, source: Database, target: Database) -> None:
        """
        An API started too early on the new database leaves an admin there: never merged.
        """
        insert(target, "users", make_user(uuid4(), "First Admin", "first@example.com"))
        before: dict[str, list[Any]] = snapshot_of(target)

        with raises(ConfigurationError, match="not empty.*Nothing was written"):
            copy_database(source, target)

        assert snapshot_of(target) == before


class TestRefusals:
    """
    What stops a copy before it writes.
    """

    @mark.parametrize("place", ["source", "destination"])
    def test_no_schema(
        self, engine: str, request: FixtureRequest, database_url: str, target_url: str, place: str
    ) -> None:
        """
        A database that was not migrated gets the command to run.
        """
        with scratch_database(database_url if place == "source" else target_url) as empty:
            urls: tuple[str, str] = (
                (empty, target_url) if place == "source" else (database_url, empty)
            )

            with raises(ConfigurationError, match=f"The {place} has no schema.*uv run migrate"):
                copy_database(database_at(urls[0]), database_at(urls[1]))

    @mark.parametrize("place", ["source", "destination"])
    @mark.parametrize(
        ("revision", "advice"), [("0002", "run `uv run migrate`"), ("9999", "use the migrate-db")]
    )
    def test_another_revision(
        self, source: Database, target: Database, place: str, revision: str, advice: str
    ) -> None:
        """
        An older schema has to be migrated, and a newer one needs the version that knows it.
        """
        database: Database = source if place == "source" else target
        head: dict[str, Any] | None = database.fetch_one("SELECT version_num FROM alembic_version")
        assert head is not None

        database.execute("UPDATE alembic_version SET version_num = %s", [revision])

        try:
            with raises(ConfigurationError, match=f"The {place} is at revision {revision}") as e:
                copy_database(source, target)
        finally:
            database.execute("UPDATE alembic_version SET version_num = %s", [head["version_num"]])

        assert advice in str(e.value)
        assert is_empty(target)

    def test_the_same_engine(self, source: Database) -> None:
        """
        Two databases of one engine have better tools, and may even be the same database.
        """
        with raises(ConfigurationError, match="pg_dump or mysqldump"):
            copy_database(source, source)

    @mark.only_on("postgresql")
    @mark.parametrize(
        ("table", "column", "limit", "owner"),
        [
            ("users", "name", 255, f"id {ANA}"),
            ("users", "email", 320, f"id {ANA}"),
            ("users", "password", 255, f"id {ANA}"),
            ("refresh_tokens", "token_hash", 64, f"user_id {BIA}"),
            ("personal_access_tokens", "name", 100, f"id {TOKEN}"),
            ("personal_access_tokens", "token_hash", 64, f"id {TOKEN}"),
            ("user_invites", "invite_hash", 64, f"user_id {PIA}"),
        ],
    )
    def test_too_long(
        self,
        source: Database,
        target: Database,
        monkeypatch: MonkeyPatch,
        table: LiteralString,
        column: LiteralString,
        limit: int,
        owner: str,
    ) -> None:
        """
        A text longer than MySQL's column is refused before any write, and one that just fits is
        not. The error names the row and the column, never the value.
        """
        row_id: str = owner.split()[1]
        key: LiteralString = "id" if owner.startswith("id") else "user_id"

        def set_length(length: int) -> None:
            """
            Give the column a text of this length, in letters of more than a byte.
            """
            assert source.execute(
                f"UPDATE {table} SET {column} = %s WHERE {key} = %s", ["é" * length, UUID(row_id)]
            )

        set_length(limit)
        assert not copy_database(source, target, check_only=True).already_there

        set_length(limit + 1)
        monkeypatch.setattr(target, "execute", None)

        with raises(ConfigurationError) as error:
            copy_database(source, target)

        assert str(error.value) == (
            f"{table}.{column} does not fit in MySQL, at most {limit} characters ({owner}). "
            "Nothing was written."
        )

    @mark.only_on("postgresql")
    @mark.parametrize(
        "time", ["infinity", "-infinity", "0999-12-31", "10000-01-01", "0044-03-15 BC"]
    )
    def test_time_out_of_range(self, source: Database, target: Database, time: str) -> None:
        """
        PostgreSQL has times that neither MySQL nor Python can hold.
        """
        source.execute("UPDATE users SET updated_at = %s::timestamptz WHERE id = %s", [time, CAU])

        with raises(ConfigurationError, match=f"^users.updated_at has a time.*{CAU}") as error:
            copy_database(source, target)

        assert time not in str(error.value)
        assert is_empty(target)

    @mark.only_on("mysql")
    def test_nul_character(self, source: Database, target: Database) -> None:
        """
        MySQL takes a NUL in a text and PostgreSQL does not.
        """
        source.execute("UPDATE users SET name = %s WHERE id = %s", ["Cau\0 Reis", CAU])

        with raises(ConfigurationError, match=f"^users.name has a NUL.*{CAU}") as error:
            copy_database(source, target)

        assert "Reis" not in str(error.value)
        assert is_empty(target)

    @mark.only_on("postgresql")
    def test_emails_that_are_the_same_to_the_other(
        self, source: Database, target: Database
    ) -> None:
        """
        MySQL's LOWER() cuts an email with a capital that no stored email has. Two put there by
        hand are then the same: refused, with everything undone.
        """
        insert(source, "users", make_user(uuid4(), "Ana Lima", "Ⱥana@example.com"))
        insert(source, "users", make_user(uuid4(), "Bia Lima", "Ⱥbia@example.com"))

        with raises(ConfigurationError, match="MySQL refused a row") as error:
            copy_database(source, target)

        assert "ana@" not in str(error.value)
        assert is_empty(target)


class TestTwoAtOnce:
    """
    Two runs on one destination.
    """

    @mark.parametrize("same_source", [True, False])
    def test_the_second_waits(
        self,
        source: Database,
        target_url: str,
        target: Database,
        database_url: str,
        monkeypatch: MonkeyPatch,
        same_source: bool,
    ) -> None:
        """
        The second run starts when the first has written but not committed. It waits, and then
        finds its own rows there, or somebody else's. Without the lock, two sources with no row in
        common would both commit.
        """
        with scratch_database(database_url) as other_url:
            upgrade(other_url)
            other: Database = source if same_source else database_at(other_url)

            if not same_source:
                insert(other, "users", make_user(uuid4(), "Leo Reis", "leo@example.com"))

            first: Database = database_at(target_url)
            second: Database = database_at(target_url)
            execute: Callable[..., int] = first.execute
            written: Event = Event()
            go_on: Event = Event()
            outcomes: list[CopyResult | Exception] = []

            def pause_at_the_end(query: LiteralString, parameters: Sequence[Any] = ()) -> int:
                """
                Stop with every row written and nothing committed.
                """
                count: int = execute(query, parameters)

                if "user_invites" in query:
                    written.set()
                    go_on.wait(30)

                return count

            def run_second() -> None:
                """
                Run the second copy and keep what came out of it.
                """
                try:
                    outcomes.append(copy_database(other, second))
                except Exception as exception:
                    outcomes.append(exception)

            monkeypatch.setattr(first, "execute", pause_at_the_end)
            runs: list[Thread] = [
                Thread(target=copy_database, args=(source, first)),
                Thread(target=run_second),
            ]

            runs[0].start()
            assert written.wait(30)
            runs[1].start()
            runs[1].join(1)
            waited: bool = runs[1].is_alive()
            go_on.set()

            for run in runs:
                run.join(30)

            assert waited
            assert snapshot_of(target) == snapshot_of(source)

            if same_source:
                assert outcomes == [CopyResult(already_there=True, rows=COUNTS)]
            else:
                assert "not exactly the source's" in str(outcomes[0])


class TestCommand:
    """
    `uv run migrate-db` itself.
    """

    @fixture(autouse=True)
    def urls(self, monkeypatch: MonkeyPatch, database_url: str, target_url: str) -> None:
        """
        Put the two URLs in the environment and no option on the command line.
        """
        monkeypatch.setenv("SOURCE_DATABASE_URL", database_url)
        monkeypatch.setenv("DATABASE_URL", target_url)
        monkeypatch.setattr("sys.argv", ["migrate-db"])

    def refused(self, capsys: CaptureFixture[str]) -> str:
        """
        Run the command, which must fail with one line on stderr.

        Returns:
            str: The line.
        """
        with raises(SystemExit) as exit_:
            migrate_db.main()

        output: Any = capsys.readouterr()

        assert exit_.value.code == 1
        assert output.out == ""
        assert output.err.count("\n") == 1

        return output.err

    def test_check_then_copy_then_again(
        self,
        source: Database,
        target: Database,
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        --check writes nothing, the copy says what it copied and a second run that it is done.
        """
        direction: str = f"{source.engine.title} to {target.engine.title}"

        with monkeypatch.context() as patch:
            patch.setattr("sys.argv", ["migrate-db", "--check"])
            migrate_db.main()

        assert capsys.readouterr().out.splitlines() == [
            "  ✓ Users: 4 to copy.",
            "  ✓ Refresh tokens: 3 to copy.",
            "  ✓ Personal tokens: 2 to copy.",
            "  ✓ Invites: 1 to copy.",
            f"  ✓ {direction}: every check passed, and nothing was written.",
        ]
        assert is_empty(target)

        migrate_db.main()

        assert capsys.readouterr().out.splitlines() == [
            "  ✓ Users: 4 copied.",
            "  ✓ Refresh tokens: 3 copied.",
            "  ✓ Personal tokens: 2 copied.",
            "  ✓ Invites: 1 copied.",
            f"  ✓ {direction}: done, and every row was read back and compared.",
            REMINDER,
        ]
        assert snapshot_of(target) == snapshot_of(source)

        migrate_db.main()

        lines: list[str] = capsys.readouterr().out.splitlines()
        assert lines[0] == "  ✓ Users: 4 already there."
        assert lines[-2].endswith("already has exactly these rows: nothing to copy.")
        assert lines[-1] == REMINDER

    def test_check_refuses_too(
        self,
        source: Database,
        target: Database,
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        --check fails where the copy would.
        """
        insert(target, "users", make_user(uuid4(), "First Admin", "first@example.com"))
        monkeypatch.setattr("sys.argv", ["migrate-db", "--check"])

        assert "not empty" in self.refused(capsys)

    def test_unknown_option(self, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]) -> None:
        """
        A typo in --check must not start a copy. It has its own exit code.
        """
        monkeypatch.setattr(migrate_db, "copy_database", None)
        monkeypatch.setattr("sys.argv", ["migrate-db", "--chek"])

        with raises(SystemExit) as exit_:
            migrate_db.main()

        assert exit_.value.code == 2
        assert "--chek" in capsys.readouterr().err

    @mark.parametrize("variable", ["SOURCE_DATABASE_URL", "DATABASE_URL"])
    @mark.parametrize(
        "url",
        [
            "",
            "sqlite://me:s3cret@x/y",
            "mysql://me:s3cret@x/y?a=1",
            "mysql://me:s3cret@x",
            "postgresql://me:s3cret@x/y?nope=1",
            "postgresql://me:s3cret@127.0.0.1:1/y",
            "mysql://me:s3cret@127.0.0.1:1/y",
        ],
    )
    def test_wrong_url(
        self,
        engine: str,
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
        variable: str,
        url: str,
    ) -> None:
        """
        The error says which of the two variables is wrong, and quotes nothing of it.
        """
        source_is_mysql: bool = engine == "mysql"
        same_engine: bool = url.startswith("mysql" if source_is_mysql else "postgresql")

        # The other URL has to be of the other engine, or that would be the error.
        if url and same_engine == (variable == "DATABASE_URL"):
            other: str = "DATABASE_URL" if variable.startswith("SOURCE") else "SOURCE_DATABASE_URL"
            here: str = migrate_db.load_database_url(variable)
            monkeypatch.setenv(other, here)

        monkeypatch.setenv(variable, url)
        error: str = self.refused(capsys)

        assert f" {variable}" in error
        assert "s3cret" not in error
        assert "127.0.0.1" not in error

    def test_driver_error(
        self, engine: str, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        Any other error of a database shows its kind and not its message.
        """

        def fail(*_: Any, **__: Any) -> None:
            """
            Fail as a driver does.
            """
            raise InsufficientPrivilege("s3cret")

        monkeypatch.setattr(migrate_db, "copy_database", fail)
        error: str = self.refused(capsys)

        assert "(InsufficientPrivilege)" in error
        assert "s3cret" not in error


class TestApiAfterwards:
    """
    The API on the new database.
    """

    def test_nobody_notices(
        self,
        client: TestClient,
        admin: UserResponse,
        database_url: str,
        target: Database,
    ) -> None:
        """
        What was issued before the copy works after it: passwords, a refresh token, a personal
        token and an invite. A blocked user is still blocked, and a revoked token still revoked.
        """

        def login(email: str, password: str) -> Response:
            """
            Log in.
            """
            return client.post("/auth/token", data={"username": email, "password": password})

        session: dict[str, Any] = login("admin@example.com", ADMIN_PASSWORD).json()
        headers: dict[str, str] = {"Authorization": f"Bearer {session['access_token']}"}

        def create(name: str, email: str, **fields: Any) -> str:
            """
            Create a user.
            """
            answer: Response = client.post(
                "/users", headers=headers, json={"name": name, "email": email, **fields}
            )
            assert answer.status_code == 201

            return answer.json()["id"]

        create("José Conceição", "jose@bücher.example", password=USER_PASSWORD)
        create("Bia Souza", "bia@example.com", password=USER_PASSWORD)
        pending: str = create("Pia Nunes", "pia@example.com")
        invite: str = client.post(f"/users/{pending}/invite", headers=headers).json()["invite"]
        token: str = client.post(
            "/users/me/tokens", headers=headers, json={"name": "ci", "scope": "read"}
        ).json()["token"]
        spent: str = login("jose@bücher.example", USER_PASSWORD).json()["refresh_token"]
        rotated: Response = client.post("/auth/refresh", json={"refresh_token": spent})
        assert rotated.status_code == 200

        for _ in range(5):
            assert login("bia@example.com", "Wrong@123").status_code == 401

        copy_database(database_at(database_url), target)
        app.dependency_overrides[get_db] = lambda: target

        # The access token is signed, not stored: the same JWT_SECRET_KEY is enough.
        users: Any = client.get("/users", headers=headers).json()
        assert users["total"] == 4

        assert login("admin@example.com", ADMIN_PASSWORD).status_code == 200
        assert login("jose@bücher.example", USER_PASSWORD).status_code == 200
        assert login("jose@bücher.example", "Wrong@123").status_code == 401
        assert login("bia@example.com", USER_PASSWORD).json() == {"detail": "User is blocked."}

        refresh: dict[str, str] = {"refresh_token": session["refresh_token"]}
        assert client.post("/auth/refresh", json=refresh).status_code == 200
        assert client.post("/auth/refresh", json={"refresh_token": spent}).status_code == 401

        me: Any = client.get("/users/me", headers={"Authorization": f"Bearer {token}"}).json()
        assert (me["email"], me["token_scope"]) == ("admin@example.com", "read")

        accepted: Response = client.post(
            "/auth/accept-invite", json={"invite": invite, "password": "Piaa@12345"}
        )
        assert accepted.status_code == 204
        assert login("pia@example.com", "Piaa@12345").status_code == 200
