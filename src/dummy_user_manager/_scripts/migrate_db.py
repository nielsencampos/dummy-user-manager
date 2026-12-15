"""
Migrate DB Script

Moves the data from PostgreSQL to MySQL, or from MySQL to PostgreSQL: users, refresh tokens,
personal tokens and invites, with their ids, password hashes, states and times. From the database in
SOURCE_DATABASE_URL, which is only read, to the one in DATABASE_URL, after `uv run migrate` has
created its schema. Stop the API first: what it writes after the copy starts is left behind.

An empty destination gets everything, in one transaction. One that already has exactly the same rows
is left as it is, with exit code 0. Anything else is refused, and nothing is written.

Exit codes, the same with --check: 0 when the rows were copied, could be, or were already there; 1
when the copy was refused or failed; 2 for an option that does not exist.

The URLs carry passwords, so they come from the environment only, never from an argument.

Usage:
    uv run --env-file .env migrate-db [--check]
"""

from __future__ import annotations

import sys
from argparse import ArgumentParser, Namespace
from sys import exit as sys_exit
from typing import Final

from dummy_user_manager.core import ConfigurationError, load_database_url
from dummy_user_manager.db import (
    DRIVER_ERRORS,
    UNAVAILABLE_ERRORS,
    Connection,
    CopyResult,
    Database,
    Engine,
    copy_database,
    engine_for,
)

SOURCE_VARIABLE: Final[str] = "SOURCE_DATABASE_URL"
TARGET_VARIABLE: Final[str] = "DATABASE_URL"


def _database(variable: str) -> Database:
    """
    Build the Database of one of the two URLs. Nothing is opened yet.

    Args:
        variable (str): The environment variable with the URL.

    Returns:
        Database: The database, whose connection error names the variable.

    Raises:
        ConfigurationError: If the variable is missing or invalid.
    """
    url: str = load_database_url(variable)
    engine: Engine = engine_for(url)

    def connect() -> Connection:
        """
        Open a connection.

        Returns:
            Connection: The connection.

        Raises:
            ConfigurationError: If the database cannot be reached.
        """
        try:
            return engine.connect(url)
        except UNAVAILABLE_ERRORS:
            # The driver's message may carry the host and user.
            raise ConfigurationError(
                f"Could not connect to the database in {variable}: check the URL and that it is "
                "running."
            ) from None

    return Database(connect, engine)


def main() -> None:
    """
    Copy SOURCE_DATABASE_URL into DATABASE_URL, or only check whether that would work.
    """
    parser: ArgumentParser = ArgumentParser(
        prog="migrate-db",
        description=f"Copy all the data from the database in {SOURCE_VARIABLE} to the empty one in "
        f"{TARGET_VARIABLE}, from PostgreSQL to MySQL or back.",
    )
    parser.add_argument("--check", action="store_true", help="make every check and write nothing")
    arguments: Namespace = parser.parse_args()

    try:
        source: Database = _database(SOURCE_VARIABLE)
        target: Database = _database(TARGET_VARIABLE)
        result: CopyResult = copy_database(source, target, check_only=arguments.check)
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)
        sys_exit(1)
    except DRIVER_ERRORS as exception:
        # All or nothing, even when the connection was lost during the commit: the next run tells.
        print(
            f"  ✗ A database failed during the copy ({type(exception).__name__}). Run migrate-db "
            "again: it copies everything, or finds it already done.",
            file=sys.stderr,
        )
        sys_exit(1)

    done: str = "to copy" if arguments.check else "copied"

    for label, count in result.rows.items():
        print(f"  ✓ {label}: {count} {'already there' if result.already_there else done}.")

    direction: str = f"{source.engine.title} to {target.engine.title}"

    if result.already_there:
        print("  ✓ The destination already has exactly these rows: nothing to copy.")
    elif arguments.check:
        print(f"  ✓ {direction}: every check passed, and nothing was written.")
    else:
        print(f"  ✓ {direction}: done, and every row was read back and compared.")

    if not arguments.check:
        print(
            f"  → Once the API works on the new database, remove {SOURCE_VARIABLE} from .env: it "
            "still has the old database's password."
        )


if __name__ == "__main__":
    main()
