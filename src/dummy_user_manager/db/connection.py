"""
Database Connection

Manages the DuckDB connection and table initialization.
"""

from __future__ import annotations

from os import getenv, makedirs
from os.path import dirname
from pathlib import Path
from typing import Final

from duckdb import DuckDBPyConnection, connect
from loguru import logger

PROJECT_ROOT: Final[Path] = Path(__file__).parents[3]
DB_PATH: Final[str] = getenv("DB_PATH") or str(PROJECT_ROOT / "data" / "users.duckdb")

CREATE_USERS_TABLE: Final[str] = """
CREATE TABLE IF NOT EXISTS users (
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
);
"""

# A users table created by v1 has no role column. DuckDB cannot add a column with NOT NULL,
# so this one only has the default; the application only ever writes 'admin' or 'user'.
ADD_ROLE_COLUMN: Final[str] = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR DEFAULT 'user';
"""

# No foreign key to users: DuckDB has no ON DELETE CASCADE, so the service deletes a user's
# tokens before deleting the user.
CREATE_REFRESH_TOKENS_TABLE: Final[str] = """
CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_hash VARCHAR   PRIMARY KEY,
    user_id    VARCHAR   NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    revoked_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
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


def create_schema(connection: DuckDBPyConnection) -> None:
    """
    Create the tables, and add the columns a database from an older version lacks.

    Args:
        connection (DuckDBPyConnection): The connection to create the schema on.
    """
    connection.execute(CREATE_USERS_TABLE)
    connection.execute(ADD_ROLE_COLUMN)
    connection.execute(CREATE_REFRESH_TOKENS_TABLE)


def init_db() -> None:
    """
    Create the database schema if it does not already exist.
    """
    connection: DuckDBPyConnection = get_connection()

    create_schema(connection)

    connection.close()

    logger.info("Database initialized at '{}'.", DB_PATH)
