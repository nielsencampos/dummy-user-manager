"""
Migrate From DuckDB Script

One-off copy of a 2.x DuckDB file (users and refresh tokens) into the PostgreSQL database of 3.x,
after `uv run migrate` has created its schema. IDs, password hashes, state and timestamps are
kept, so users log in as before and their refresh tokens keep working.

Idempotent: a user whose id or email is already in PostgreSQL is skipped, and so is a token whose
hash is already there or whose user was not copied. It all runs in one transaction: a failure
copies nothing. The DuckDB file is opened read-only and never changed.

PostgreSQL only: on a MySQL DATABASE_URL it says so and stops.

DuckDB stored naive timestamps; they are read as UTC (what the 2.x image and the app wrote).

Usage:
    uv run --extra duckdb migrate-from-duckdb [path/to/users.duckdb]
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser, Namespace
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from sys import exit as sys_exit
from typing import TYPE_CHECKING, Any, Final

from psycopg import Connection, OperationalError

from dummy_user_manager.core import MYSQL_SCHEME, ConfigurationError, load_database_url
from dummy_user_manager.db.engines import PostgreSQL

if TYPE_CHECKING:
    from duckdb import DuckDBPyConnection

DEFAULT_DUCKDB_PATH: Final[str] = "data/users.duckdb"

INSERT_USER: Final[str] = """
INSERT INTO users (
    id, name, email, password, role, is_active, is_blocked, failed_login_attempts,
    created_at, updated_at
)
VALUES (%s, %s, lower(%s), %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT DO NOTHING
"""

# Only for a user that exists in PostgreSQL: DuckDB had no foreign key, so orphans are possible.
INSERT_TOKEN: Final[str] = """
INSERT INTO refresh_tokens (token_hash, user_id, expires_at, revoked_at, created_at)
SELECT %s, %s, %s, %s, %s
WHERE EXISTS (SELECT 1 FROM users WHERE id = %s)
ON CONFLICT DO NOTHING
"""


@dataclass(frozen=True)
class CopyResult:
    """
    What a copy did.

    Attributes:
        users_copied (int): Users inserted into PostgreSQL.
        users_skipped (int): Users already there (same id or email).
        tokens_copied (int): Refresh tokens inserted.
        tokens_skipped (int): Refresh tokens already there, or whose user is not in PostgreSQL.
    """

    users_copied: int
    users_skipped: int
    tokens_copied: int
    tokens_skipped: int


def _as_utc(value: datetime | None) -> datetime | None:
    """
    Mark a naive DuckDB timestamp as UTC; leave an aware one (or None) as it is.

    Args:
        value (datetime | None): The timestamp read from DuckDB.

    Returns:
        datetime | None: The aware timestamp.
    """
    if value is None or value.tzinfo is not None:
        return value

    return value.replace(tzinfo=UTC)


def _columns(source: DuckDBPyConnection, table: str) -> set[str]:
    """
    Return the columns of a DuckDB table; empty when the table does not exist.

    Args:
        source (DuckDBPyConnection): The DuckDB connection.
        table (str): The table name.

    Returns:
        set[str]: The column names.
    """
    rows: list[tuple[Any, ...]] = source.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_name = ?", [table]
    ).fetchall()

    return {row[0] for row in rows}


def copy_from_duckdb(source: DuckDBPyConnection, target: Connection[Any]) -> CopyResult:
    """
    Copy the users and refresh tokens of a DuckDB database into PostgreSQL, in one transaction.

    A 1.x file (no role column, no refresh_tokens table) works too: its users get the `user`
    role.

    Args:
        source (DuckDBPyConnection): The DuckDB connection, ideally read-only.
        target (Connection[Any]): The PostgreSQL connection, on a migrated schema.

    Returns:
        CopyResult: How many rows were copied and skipped.

    Raises:
        ConfigurationError: If the DuckDB file has no users table, or PostgreSQL has no schema.
    """
    user_columns: set[str] = _columns(source, "users")

    if not user_columns:
        raise ConfigurationError("The DuckDB file has no users table.")

    schema_row: tuple[Any, ...] | None = target.execute(
        "SELECT to_regclass('public.users') IS NOT NULL "
        "AND to_regclass('public.refresh_tokens') IS NOT NULL"
    ).fetchone()

    if schema_row is None or not schema_row[0]:
        raise ConfigurationError("PostgreSQL has no schema yet: run `uv run migrate` first.")

    role: str = "COALESCE(role, 'user')" if "role" in user_columns else "'user'"
    users: list[tuple[Any, ...]] = source.execute(
        f"SELECT id, name, email, password, {role}, is_active, is_blocked, "
        "failed_login_attempts, created_at, updated_at FROM users ORDER BY created_at, id"
    ).fetchall()
    tokens: list[tuple[Any, ...]] = []

    if _columns(source, "refresh_tokens"):
        tokens = source.execute(
            "SELECT token_hash, user_id, expires_at, revoked_at, created_at "
            "FROM refresh_tokens ORDER BY created_at, token_hash"
        ).fetchall()

    users_copied: int = 0
    tokens_copied: int = 0

    with target.transaction(), target.cursor() as cursor:
        for user_id, name, email, password, user_role, *state, created, updated in users:
            cursor.execute(
                INSERT_USER,
                [
                    user_id,
                    name,
                    email,
                    password,
                    user_role,
                    *state,
                    _as_utc(created),
                    _as_utc(updated),
                ],
            )
            users_copied += cursor.rowcount

        for token_hash, owner, expires, revoked, created in tokens:
            cursor.execute(
                INSERT_TOKEN,
                [token_hash, owner, _as_utc(expires), _as_utc(revoked), _as_utc(created), owner],
            )
            tokens_copied += cursor.rowcount

    return CopyResult(
        users_copied=users_copied,
        users_skipped=len(users) - users_copied,
        tokens_copied=tokens_copied,
        tokens_skipped=len(tokens) - tokens_copied,
    )


def main() -> None:
    """
    Copy the DuckDB file given on the command line (or data/users.duckdb) into DATABASE_URL.
    """
    parser: ArgumentParser = ArgumentParser(
        prog="migrate-from-duckdb",
        description="Copy users and refresh tokens from a 2.x DuckDB file into PostgreSQL.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=DEFAULT_DUCKDB_PATH,
        help=f"the DuckDB file (default: {DEFAULT_DUCKDB_PATH})",
    )
    arguments: Namespace = parser.parse_args()
    path: Path = Path(arguments.path)

    try:
        from duckdb import connect as duckdb_connect
    except ImportError:
        print(
            "  ✗ DuckDB is not installed: run `uv run --extra duckdb migrate-from-duckdb`.",
            file=sys.stderr,
        )
        sys_exit(1)

    if not path.is_file():
        print(f"  ✗ No DuckDB file at '{path}'.", file=sys.stderr)
        sys_exit(1)

    source: DuckDBPyConnection = duckdb_connect(str(path), read_only=True)

    try:
        url: str = load_database_url()

        if url.startswith(MYSQL_SCHEME):
            raise ConfigurationError(
                "migrate-from-duckdb copies into PostgreSQL only: set DATABASE_URL to a "
                "postgresql:// URL."
            )

        with PostgreSQL().connect(url) as target:
            result: CopyResult = copy_from_duckdb(source, target)
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)
        sys_exit(1)
    except OperationalError:
        # The driver's message may carry the host and user; the URL's password never reaches it.
        print(
            "  ✗ Could not connect to the database: check DATABASE_URL and that it is running.",
            file=sys.stderr,
        )
        sys_exit(1)
    finally:
        source.close()

    print(f"  ✓ Users: {result.users_copied} copied, {result.users_skipped} already there.")
    print(
        f"  ✓ Refresh tokens: {result.tokens_copied} copied, "
        f"{result.tokens_skipped} already there or without a user."
    )


if __name__ == "__main__":
    main()
