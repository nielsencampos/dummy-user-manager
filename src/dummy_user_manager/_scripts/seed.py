"""
Seed Script

Inserts 26 dummy users (A-Z), all with the `user` role, into the database, skipping
duplicates. It never creates an admin: use `uv run create-admin` for that.

It writes through the repository, not UserService, so the breached password check does not run:
the dummy passwords are public and weak on purpose, and seeding needs no network.

Run `uv run migrate` first: the script does not create the schema.

Usage:
    uv run seed
"""

from __future__ import annotations

import sys
from sys import exit as sys_exit
from typing import Any, Final

from bcrypt import gensalt, hashpw
from psycopg import OperationalError
from psycopg.errors import UndefinedTable

from dummy_user_manager.core import ConfigurationError, EmailAlreadyExistsError
from dummy_user_manager.db import get_connection
from dummy_user_manager.repositories import UserRepository


def _hash_password(plain: str) -> str:
    """
    Return the bcrypt hash of a plain-text password.

    Args:
        plain (str): The plain-text password to hash.

    Returns:
        str: The bcrypt-hashed password.
    """
    return hashpw(plain.encode(), gensalt()).decode()


DUMMY_USERS: Final[list[dict[str, str]]] = [
    {"name": "Alice Silva", "email": "alice@example.com", "password": "Alice@1234"},
    {"name": "Bob Ferreira", "email": "bob@example.com", "password": "Bob@12345"},
    {"name": "Carol Mendes", "email": "carol@example.com", "password": "Carol@123"},
    {"name": "David Souza", "email": "david@example.com", "password": "David@123"},
    {"name": "Eva Rodrigues", "email": "eva@example.com", "password": "Eva@12345"},
    {"name": "Fernanda Costa", "email": "fernanda@example.com", "password": "Fern@1234"},
    {"name": "Gabriel Lima", "email": "gabriel@example.com", "password": "Gab@12345"},
    {"name": "Helena Torres", "email": "helena@example.com", "password": "Hel@12345"},
    {"name": "Igor Pereira", "email": "igor@example.com", "password": "Igor@1234"},
    {"name": "Julia Carvalho", "email": "julia@example.com", "password": "Jul@12345"},
    {"name": "Kaio Santana", "email": "kaio@example.com", "password": "Kaio@1234"},
    {"name": "Laura Nunes", "email": "laura@example.com", "password": "Lau@12345"},
    {"name": "Marcos Almeida", "email": "marcos@example.com", "password": "Marc@1234"},
    {"name": "Nina Barbosa", "email": "nina@example.com", "password": "Nina@1234"},
    {"name": "Otavio Freitas", "email": "otavio@example.com", "password": "Ota@12345"},
    {"name": "Patricia Gomes", "email": "patricia@example.com", "password": "Pat@12345"},
    {"name": "Quintino Ramos", "email": "quintino@example.com", "password": "Qui@12345"},
    {"name": "Renata Cardoso", "email": "renata@example.com", "password": "Ren@12345"},
    {"name": "Samuel Teixeira", "email": "samuel@example.com", "password": "Sam@12345"},
    {"name": "Tatiane Vieira", "email": "tatiane@example.com", "password": "Tat@12345"},
    {"name": "Ulisses Correia", "email": "ulisses@example.com", "password": "Uli@12345"},
    {"name": "Vanessa Pinto", "email": "vanessa@example.com", "password": "Van@12345"},
    {"name": "Wagner Rocha", "email": "wagner@example.com", "password": "Wag@12345"},
    {"name": "Xenha Oliveira", "email": "xenha@example.com", "password": "Xen@12345"},
    {"name": "Yasmin Farias", "email": "yasmin@example.com", "password": "Yas@12345"},
    {"name": "Zara Moreira", "email": "zara@example.com", "password": "Zara@1234"},
]


def main() -> None:
    """
    Insert the dummy users into DATABASE_URL, skipping the ones that already exist.
    """
    created: int = 0
    skipped: int = 0

    try:
        with get_connection() as connection:
            repository: UserRepository = UserRepository(connection)

            for user in DUMMY_USERS:
                try:
                    hashed: str = _hash_password(user["password"])
                    result: dict[str, Any] = repository.create(
                        name=user["name"],
                        email=user["email"],
                        hashed_password=hashed,
                    )
                except EmailAlreadyExistsError as exception:
                    print(f"  Skipped {user['email']}: {exception}")
                    skipped += 1

                    continue

                print(f"  Created: {result['name']} <{result['email']}> (id={result['id']})")
                created += 1
    except ConfigurationError as exception:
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

    print(f"\nDone. {created} user(s) created, {skipped} skipped.")


if __name__ == "__main__":
    main()
