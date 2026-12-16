"""
Engines package

One module per database, and the choice between them by the scheme of the URL.
"""

from __future__ import annotations

from typing import Final

from psycopg import Error as PostgreSQLError
from psycopg import IntegrityError as PostgreSQLIntegrityError
from psycopg import OperationalError as PostgreSQLOperationalError
from pymysql.err import Error as MySQLError
from pymysql.err import IntegrityError as MySQLIntegrityError
from pymysql.err import OperationalError as MySQLOperationalError

from dummy_user_manager.core import MYSQL_SCHEME

from .base import Connection, Cursor, Engine, Pool
from .mysql import MySQL
from .postgresql import PostgreSQL

ENGINES: Final[tuple[Engine, Engine]] = (PostgreSQL(), MySQL())

# The database cannot be reached, or stopped answering.
UNAVAILABLE_ERRORS: Final[tuple[type[Exception], ...]] = (
    PostgreSQLOperationalError,
    MySQLOperationalError,
)

# A row breaks a constraint, such as a unique index.
INTEGRITY_ERRORS: Final[tuple[type[Exception], ...]] = (
    PostgreSQLIntegrityError,
    MySQLIntegrityError,
)

# Anything the drivers raise. The message may carry the host, the user or a value.
DRIVER_ERRORS: Final[tuple[type[Exception], ...]] = (PostgreSQLError, MySQLError)


def engine_for(url: str) -> Engine:
    """
    Return the engine a database URL is for.

    Args:
        url (str): The URL, already checked by load_database_url().

    Returns:
        Engine: MySQL for `mysql://`, PostgreSQL for the rest.
    """
    return ENGINES[1] if url.startswith(MYSQL_SCHEME) else ENGINES[0]


def explain_error(exception: Exception) -> str | None:
    """
    Explain a database error to whoever runs a script, without the driver's message, which may
    carry the host and the user.

    Args:
        exception (Exception): The error.

    Returns:
        str | None: What to do about it, or None when the error is not an expected one.
    """
    if any(engine.is_missing_table(exception) for engine in ENGINES):
        return "The database has no schema yet: run `uv run migrate` first."

    if isinstance(exception, UNAVAILABLE_ERRORS):
        return "Could not connect to the database: check DATABASE_URL and that it is running."

    return None


__all__ = [
    "DRIVER_ERRORS",
    "ENGINES",
    "INTEGRITY_ERRORS",
    "UNAVAILABLE_ERRORS",
    "Connection",
    "Cursor",
    "Engine",
    "MySQL",
    "Pool",
    "PostgreSQL",
    "engine_for",
    "explain_error",
]
