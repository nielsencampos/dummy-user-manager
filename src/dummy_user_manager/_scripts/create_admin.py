"""
Create Admin Script

Creates an admin user. Reads ADMIN_NAME, ADMIN_EMAIL and ADMIN_PASSWORD from the environment and
asks for any that are missing (the password without echoing it). The password goes through the
breached password check, as BREACHED_PASSWORD_CHECK says. Run `uv run migrate` first: the script
does not create the schema.

Usage:
    uv run create-admin
"""

from __future__ import annotations

import sys
from getpass import getpass
from os import getenv
from sys import exit as sys_exit

from psycopg import OperationalError
from psycopg.errors import UndefinedTable
from pydantic import ValidationError

from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import (
    BreachCheckMode,
    BreachedPasswordError,
    ConfigurationError,
    EmailAlreadyExistsError,
    load_breach_check_mode,
)
from dummy_user_manager.db import Database, get_connection
from dummy_user_manager.repositories import (
    InviteRepository,
    RefreshTokenRepository,
    UserRepository,
)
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
    Validate the admin's data and create the admin in DATABASE_URL.
    """
    try:
        payload: UserCreate = UserCreate(
            name=ask("ADMIN_NAME", "Name (first and last): "),
            email=ask("ADMIN_EMAIL", "Email: "),
            password=ask("ADMIN_PASSWORD", "Password: ", secret=True),
        )
    except ValidationError as exception:
        for error in exception.errors():
            print(f"  ✗ {error['loc'][0]}: {error['msg']}", file=sys.stderr)

        sys_exit(1)

    try:
        breach_mode: BreachCheckMode = load_breach_check_mode()
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)

        sys_exit(1)

    pwned: PwnedPasswordsClient = PwnedPasswordsClient()

    try:
        database: Database = Database(get_connection)
        service: UserService = UserService(
            UserRepository(database),
            RefreshTokenRepository(database),
            InviteRepository(database),
            pwned,
            breach_mode,
        )
        admin: UserResponse = service.create_admin(payload)
    except (ConfigurationError, EmailAlreadyExistsError, BreachedPasswordError) as exception:
        print(f"  ✗ {exception}", file=sys.stderr)

        sys_exit(1)
    except UndefinedTable:
        print("  ✗ The database has no schema yet: run `uv run migrate` first.", file=sys.stderr)

        sys_exit(1)
    except OperationalError:
        # The driver's message may carry the host and user; the URL's password never reaches it.
        print(
            "  ✗ Could not connect to the database: check DATABASE_URL and that it is running.",
            file=sys.stderr,
        )

        sys_exit(1)
    finally:
        pwned.close()

    print(f"  ✓ Admin created: {admin.name} <{admin.email}> (id={admin.id})")


if __name__ == "__main__":
    main()
