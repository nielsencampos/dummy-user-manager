"""
Create Admin Script

Creates an admin user. Reads ADMIN_NAME, ADMIN_EMAIL and ADMIN_PASSWORD from the environment and
asks for any that are missing (the password without echoing it). The password goes through the
breached password check, as BREACHED_PASSWORD_CHECK says.

Usage:
    uv run create-admin
"""

from __future__ import annotations

from getpass import getpass
from os import getenv
from sys import exit as sys_exit

from duckdb import DuckDBPyConnection
from pydantic import ValidationError

from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import (
    BreachCheckMode,
    BreachedPasswordError,
    ConfigurationError,
    EmailAlreadyExistsError,
    load_breach_check_mode,
)
from dummy_user_manager.db import get_connection, init_db
from dummy_user_manager.repositories import RefreshTokenRepository, UserRepository
from dummy_user_manager.schemas import UserCreate, UserResponse
from dummy_user_manager.services import UserService


def ask(variable: str, prompt: str, secret: bool = False) -> str:
    """
    Return an environment variable, or ask for it when it is not set.

    Args:
        variable (str): The environment variable to read first.
        prompt (str): The question shown when the variable is not set.
        secret (bool): Hide what is typed (for the password).

    Returns:
        str: The value.
    """
    value: str = getenv(variable, "")

    if value:
        return value

    return getpass(prompt) if secret else input(prompt)


def main() -> None:
    """
    Validate the admin's data, initialize the database and create the admin.
    """
    try:
        payload: UserCreate = UserCreate(
            name=ask("ADMIN_NAME", "Name (first and last): "),
            email=ask("ADMIN_EMAIL", "Email: "),
            password=ask("ADMIN_PASSWORD", "Password: ", secret=True),
        )
    except ValidationError as exception:
        for error in exception.errors():
            print(f"  ✗ {error['loc'][0]}: {error['msg']}")

        sys_exit(1)

    try:
        breach_mode: BreachCheckMode = load_breach_check_mode()
    except ConfigurationError as exception:
        print(f"  ✗ {exception}")

        sys_exit(1)

    init_db()

    connection: DuckDBPyConnection = get_connection()
    pwned: PwnedPasswordsClient = PwnedPasswordsClient()

    try:
        service: UserService = UserService(
            UserRepository(connection), RefreshTokenRepository(connection), pwned, breach_mode
        )
        admin: UserResponse = service.create_admin(payload)
    except (EmailAlreadyExistsError, BreachedPasswordError) as exception:
        print(f"  ✗ {exception}")

        sys_exit(1)
    finally:
        pwned.close()
        connection.close()

    print(f"  ✓ Admin created: {admin.name} <{admin.email}> (id={admin.id})")


if __name__ == "__main__":
    main()
