"""
Database Connection

Manages the DuckDB connection and table initialization.
"""

from __future__ import annotations

from os import getenv, makedirs
from os.path import dirname
from typing import Final

from duckdb import DuckDBPyConnection, connect
from loguru import logger

DB_PATH: Final[str] = getenv("DB_PATH", "data/users.duckdb")

CREATE_USERS_TABLE: Final[str] = """
CREATE TABLE IF NOT EXISTS users (
    id          VARCHAR PRIMARY KEY,
    name        VARCHAR NOT NULL,
    email       VARCHAR NOT NULL UNIQUE,
    password    VARCHAR NOT NULL,
    is_active   BOOLEAN NOT NULL DEFAULT true,
    created_at  TIMESTAMP NOT NULL,
    updated_at  TIMESTAMP NOT NULL
);
"""


def get_connection() -> DuckDBPyConnection:
    """
    Open and return a DuckDB connection, creating the data directory if needed.

    Returns:
        DuckDBPyConnection: An active connection to the DuckDB database.
    """
    makedirs(dirname(DB_PATH), exist_ok=True)

    return connect(DB_PATH)


def init_db() -> None:
    """
    Create the users table if it does not already exist.

    Returns:
        None
    """
    conn: DuckDBPyConnection = get_connection()
    conn.execute(CREATE_USERS_TABLE)
    conn.close()
    logger.info("Database initialized at '{}'.", DB_PATH)
