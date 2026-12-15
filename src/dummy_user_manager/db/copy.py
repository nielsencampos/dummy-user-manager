"""
Database Copy

Copies every row from a database to an empty one of the other engine, as they are: ids, password
hashes, states and times included. It knows no driver: both databases give and take the same Python
values (see the engines package).

The source is read in one snapshot that the server keeps read-only. The destination gets everything
in one transaction, which commits only after every row was read back and compared.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Final, LiteralString
from uuid import UUID

from alembic.script import ScriptDirectory

from dummy_user_manager.core import ConfigurationError

from .database import Database
from .engines import INTEGRITY_ERRORS
from .migrate import SCRIPT_LOCATION

# How many rows are in memory at once, and in one INSERT. PostgreSQL takes 65,535 values in one.
BATCH_SIZE: Final[int] = 1000

# What MySQL promises for a DATETIME. Python cannot hold PostgreSQL's `infinity` nor a year 0.
FIRST_TIME: Final[datetime] = datetime(1000, 1, 1, tzinfo=UTC)
LAST_TIME: Final[datetime] = datetime.max.replace(tzinfo=UTC)

NOTHING_WRITTEN: Final[str] = "Nothing was written."


@dataclass(frozen=True)
class Table:
    """
    A table to copy, with its columns by what a value needs on the way.

    Attributes:
        name (LiteralString): The table.
        label (str): What its rows are, for a person.
        key (LiteralString): The primary key.
        ids (tuple[LiteralString, ...]): The columns with a UUID.
        texts (tuple[LiteralString, ...]): The columns with a text.
        times (tuple[LiteralString, ...]): The columns with a time.
        others (tuple[LiteralString, ...]): The booleans and numbers.
    """

    name: LiteralString
    label: str
    key: LiteralString
    ids: tuple[LiteralString, ...]
    texts: tuple[LiteralString, ...]
    times: tuple[LiteralString, ...]
    others: tuple[LiteralString, ...] = ()

    @property
    def columns(self) -> tuple[LiteralString, ...]:
        """
        Every column of the table.

        Returns:
            tuple[LiteralString, ...]: The names.
        """
        return (*self.ids, *self.texts, *self.times, *self.others)

    def value(self, row: dict[str, Any], column: str) -> Any:
        """
        Return a value as the databases take it: an id comes as text and goes as a UUID.

        Args:
            row (dict[str, Any]): A row of this table.
            column (str): The column.

        Returns:
            Any: The value.
        """
        return UUID(row[column]) if column in self.ids else row[column]


# The users first: every other table points to them.
TABLES: Final[tuple[Table, ...]] = (
    Table(
        name="users",
        label="Users",
        key="id",
        ids=("id",),
        texts=("name", "email", "password", "role"),
        times=("created_at", "updated_at"),
        others=("is_active", "is_blocked", "is_pending", "failed_login_attempts"),
    ),
    Table(
        name="refresh_tokens",
        label="Refresh tokens",
        key="token_hash",
        ids=("user_id",),
        texts=("token_hash",),
        times=("expires_at", "revoked_at", "created_at"),
    ),
    Table(
        name="personal_access_tokens",
        label="Personal tokens",
        key="id",
        ids=("id", "user_id"),
        texts=("name", "token_hash", "scope"),
        times=("expires_at", "last_used_at", "revoked_at", "created_at"),
    ),
    Table(
        name="user_invites",
        label="Invites",
        key="user_id",
        ids=("user_id",),
        texts=("invite_hash",),
        times=("expires_at", "created_at"),
    ),
)


@dataclass(frozen=True)
class CopyResult:
    """
    What a copy did, or would do.

    Attributes:
        already_there (bool): The destination already had exactly the source's rows.
        rows (dict[str, int]): How many rows of each kind the source has.
    """

    already_there: bool
    rows: dict[str, int]


def _check_revision(database: Database, place: str) -> None:
    """
    Check that a database has the schema this version knows.

    Args:
        database (Database): The database.
        place (str): `source` or `destination`.

    Raises:
        ConfigurationError: If the migrations have not run, or stopped at another revision.
    """
    scripts: ScriptDirectory = ScriptDirectory(str(SCRIPT_LOCATION))
    head: str | None = scripts.get_current_head()
    row: dict[str, Any] | None = None

    try:
        row = database.fetch_one("SELECT version_num FROM alembic_version")
    except Exception as exception:
        if not database.engine.is_missing_table(exception):
            raise

    if row is None:
        raise ConfigurationError(
            f"The {place} has no schema: check its URL, or run `uv run migrate` with DATABASE_URL "
            f"set to it. {NOTHING_WRITTEN}"
        )

    revision: str = row["version_num"]

    if revision == head:
        return

    known: set[str] = {script.revision for script in scripts.walk_revisions()}
    advice: str = (
        "run `uv run migrate` with DATABASE_URL set to it"
        if revision in known
        else "use the migrate-db of the version that migrated it"
    )

    raise ConfigurationError(
        f"The {place} is at revision {revision}, and this version needs {head}: {advice}. "
        f"{NOTHING_WRITTEN}"
    )


def _count(database: Database) -> dict[str, int]:
    """
    Count the rows of every table.

    Args:
        database (Database): The database.

    Returns:
        dict[str, int]: Table label to number of rows.
    """
    counts: dict[str, int] = {}

    for table in TABLES:
        row: dict[str, Any] | None = database.fetch_one(f"SELECT count(*) AS n FROM {table.name}")
        counts[table.label] = row["n"] if row else 0

    return counts


def _batches(database: Database, table: Table) -> Iterator[list[dict[str, Any]]]:
    """
    Read a table in batches, each one starting after the last key of the one before.

    Args:
        database (Database): The database.
        table (Table): The table.

    Yields:
        list[dict[str, Any]]: Up to BATCH_SIZE rows.
    """
    columns: LiteralString = ", ".join(table.columns)
    end: LiteralString = f"ORDER BY {table.key} LIMIT %s"
    rows: list[dict[str, Any]] = database.fetch_all(
        f"SELECT {columns} FROM {table.name} {end}", [BATCH_SIZE]
    )

    while rows:
        yield rows

        rows = database.fetch_all(
            f"SELECT {columns} FROM {table.name} WHERE {table.key} > %s {end}",
            [table.value(rows[-1], table.key), BATCH_SIZE],
        )


def _is_same(source: Database, target: Database) -> bool:
    """
    Compare every column of every row.

    Args:
        source (Database): One database.
        target (Database): The other.

    Returns:
        bool: True when both have exactly the same rows.
    """
    if _count(source) != _count(target):
        return False

    for table in TABLES:
        columns: LiteralString = ", ".join(table.columns)

        # By key, and not side by side: each database sorts a text in its own way.
        for rows in _batches(source, table):
            keys: list[LiteralString] = ["%s"] * len(rows)
            found: list[dict[str, Any]] = target.fetch_all(
                f"SELECT {columns} FROM {table.name} WHERE {table.key} IN ({', '.join(keys)})",
                [table.value(row, table.key) for row in rows],
            )
            by_key: dict[Any, dict[str, Any]] = {row[table.key]: row for row in found}

            if any(by_key.get(row[table.key]) != row for row in rows):
                return False

    return True


def _check_values(source: Database, target: Database) -> None:
    """
    Check that the destination can hold every value of the source.

    Args:
        source (Database): The source.
        target (Database): The destination.

    Raises:
        ConfigurationError: If it cannot. It names the row and the column, never the value.
    """
    title: str = target.engine.title
    character: str | None = target.engine.refused_character
    limits: dict[tuple[str, str], int | None] = {
        (row["table_name"], row["column_name"]): row["size"]
        for row in target.fetch_all(
            "SELECT table_name AS table_name, column_name AS column_name, "
            "character_maximum_length AS size FROM information_schema.columns "
            f"WHERE table_schema = {target.engine.current_schema}"
        )
    }

    for table in TABLES:
        checks: list[tuple[str, str, LiteralString, list[Any]]] = [
            (
                column,
                "has a time out of the years 1000 to 9999",
                f"{column} NOT BETWEEN %s AND %s",
                [FIRST_TIME, LAST_TIME],
            )
            for column in table.times
        ]

        for column in table.texts:
            limit: int | None = limits[table.name, column]

            if limit is not None:
                checks.append(
                    (
                        column,
                        f"does not fit in {title}, at most {limit} characters",
                        f"char_length({column}) > %s",
                        [limit],
                    )
                )

            if character is not None:
                checks.append(
                    (
                        column,
                        f"has a NUL character, which {title} does not take",
                        f"position(%s IN {column}) > 0",
                        [character],
                    )
                )

        # The id, or the owner's: the key of a refresh token is its hash.
        row_id: LiteralString = table.ids[0]

        for column, problem, condition, parameters in checks:
            row: dict[str, Any] | None = source.fetch_one(
                f"SELECT {row_id} FROM {table.name} WHERE {condition} LIMIT 1", parameters
            )

            if row is not None:
                raise ConfigurationError(
                    f"{table.name}.{column} {problem} ({row_id} {row[row_id]}). {NOTHING_WRITTEN}"
                )


def _write(source: Database, target: Database) -> None:
    """
    Insert every row of the source into the destination.

    Args:
        source (Database): The source.
        target (Database): The destination, inside a transaction.
    """
    for table in TABLES:
        columns: LiteralString = ", ".join(table.columns)
        placeholders: list[LiteralString] = ["%s"] * len(table.columns)

        for rows in _batches(source, table):
            values: list[LiteralString] = [f"({', '.join(placeholders)})"] * len(rows)

            target.execute(
                f"INSERT INTO {table.name} ({columns}) VALUES {', '.join(values)}",
                [table.value(row, column) for row in rows for column in table.columns],
            )


def copy_database(source: Database, target: Database, check_only: bool = False) -> CopyResult:
    """
    Copy every row of a database into an empty one of the other engine. A destination that already
    has exactly the same rows is left as it is.

    Args:
        source (Database): The source, only read.
        target (Database): The destination. Its connection must close afterwards, since that is what
            frees the lock on MySQL.
        check_only (bool): Make every check and write nothing.

    Returns:
        CopyResult: What was copied, or what would be.

    Raises:
        ConfigurationError: If the copy is refused: the two are of the same engine, a schema is not
            at this version's revision, the destination has other rows or cannot hold a value.
    """
    if source.engine.name == target.engine.name:
        raise ConfigurationError(
            f"The source and the destination are both {source.engine.title}: migrate-db copies "
            "between PostgreSQL and MySQL. For two of the same, use pg_dump or mysqldump."
        )

    def work() -> CopyResult:
        """
        Compare the two databases and, when the destination is empty, fill it.

        Returns:
            CopyResult: What was copied, or what would be.

        Raises:
            ConfigurationError: If the copy is refused.
        """
        if not check_only:
            target.fetch_one(target.engine.lock_copy)

        _check_revision(source, "source")
        _check_revision(target, "destination")

        rows: dict[str, int] = _count(source)

        if any(_count(target).values()) or not any(rows.values()):
            if _is_same(source, target):
                return CopyResult(already_there=True, rows=rows)

            raise ConfigurationError(
                "The destination is not empty, and its rows are not exactly the source's. "
                f"{NOTHING_WRITTEN}"
            )

        _check_values(source, target)

        if check_only:
            return CopyResult(already_there=False, rows=rows)

        try:
            _write(source, target)
        except INTEGRITY_ERRORS:
            # The driver's message has the value.
            raise ConfigurationError(
                f"{target.engine.title} refused a row: two emails are the same to it, or something "
                f"else is writing to the destination. {NOTHING_WRITTEN}"
            ) from None

        if not _is_same(source, target):
            raise ConfigurationError(
                "The rows read back are not exactly the source's: something else may be writing to "
                f"the destination. {NOTHING_WRITTEN}"
            )

        return CopyResult(already_there=False, rows=rows)

    with source.snapshot():
        if check_only:
            with target.snapshot():
                return work()

        return target.run(work)
