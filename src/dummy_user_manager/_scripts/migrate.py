"""
Migrate Script

Brings the database schema up to date: waits for the database to accept connections, then runs
the Alembic migrations up to the latest revision. Safe to run on every deploy: an up-to-date
database is left as it is. The API does not create the schema itself.

Usage:
    uv run migrate
"""

from __future__ import annotations

import sys
from sys import exit as sys_exit
from typing import Final

from dummy_user_manager.core import ConfigurationError
from dummy_user_manager.db import UNAVAILABLE_ERRORS, upgrade, wait_for_database

WAIT_SECONDS: Final[float] = 60.0


def main() -> None:
    """
    Wait for the database, then run `alembic upgrade head` against DATABASE_URL.
    """
    try:
        wait_for_database(timeout=WAIT_SECONDS)
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)
        sys_exit(1)
    except UNAVAILABLE_ERRORS:
        # The driver's message may carry the host and user; the URL's password never reaches it.
        print(
            f"  ✗ The database did not accept connections within {WAIT_SECONDS:.0f}s.",
            file=sys.stderr,
        )
        sys_exit(1)

    try:
        upgrade()
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)
        sys_exit(1)

    print("  ✓ Database schema is up to date.")


if __name__ == "__main__":
    main()
