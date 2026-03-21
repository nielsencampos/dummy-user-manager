"""
Pytest Fixtures

Shared fixtures available to all test modules.
"""

from __future__ import annotations

from duckdb import DuckDBPyConnection, connect
from pytest import fixture

from dummy_user_manager.db.connection import CREATE_USERS_TABLE
from dummy_user_manager.repositories.user_repository import UserRepository
from dummy_user_manager.services.user_service import UserService


@fixture()
def db() -> DuckDBPyConnection:
    """
    In-memory DuckDB connection with the users table created.
    """
    conn: DuckDBPyConnection = connect(":memory:")

    conn.execute(CREATE_USERS_TABLE)

    return conn


@fixture()
def repository(db: DuckDBPyConnection) -> UserRepository:
    """
    UserRepository wired to the in-memory database.
    """
    return UserRepository(db)


@fixture()
def service(repository: UserRepository) -> UserService:
    """
    UserService wired to the in-memory repository.
    """
    return UserService(repository)
