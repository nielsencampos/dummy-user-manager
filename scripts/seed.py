#!/usr/bin/env python3
"""
Seed script — inserts dummy users directly via DuckDB.

Usage:
    uv run python scripts/seed.py
"""

from __future__ import annotations

from typing import Any, Final

from duckdb import DuckDBPyConnection
from passlib.context import CryptContext

from dummy_user_manager.db.connection import get_connection, init_db
from dummy_user_manager.repositories.user_repository import UserRepository

PWD_CONTEXT: CryptContext = CryptContext(schemes=["bcrypt"], deprecated="auto")
DUMMY_USERS: Final[list[dict[str, str]]] = [
    {"name": "Alice Silva", "email": "alice@example.com", "password": "alice123"},
    {"name": "Bob Ferreira", "email": "bob@example.com", "password": "bob12345"},
    {"name": "Carol Mendes", "email": "carol@example.com", "password": "carol123"},
    {"name": "David Souza", "email": "david@example.com", "password": "david123"},
    {"name": "Eva Rodrigues", "email": "eva@example.com", "password": "eva12345"},
    {"name": "Fernanda Costa", "email": "fernanda@example.com", "password": "fern1234"},
    {"name": "Gabriel Lima", "email": "gabriel@example.com", "password": "gab12345"},
    {"name": "Helena Torres", "email": "helena@example.com", "password": "hel12345"},
    {"name": "Igor Pereira", "email": "igor@example.com", "password": "igor1234"},
    {"name": "Julia Carvalho", "email": "julia@example.com", "password": "jul12345"},
    {"name": "Kaio Santana", "email": "kaio@example.com", "password": "kaio1234"},
    {"name": "Laura Nunes", "email": "laura@example.com", "password": "lau12345"},
    {"name": "Marcos Almeida", "email": "marcos@example.com", "password": "marc1234"},
    {"name": "Nina Barbosa", "email": "nina@example.com", "password": "nina1234"},
    {"name": "Otavio Freitas", "email": "otavio@example.com", "password": "ota12345"},
    {"name": "Patricia Gomes", "email": "patricia@example.com", "password": "pat12345"},
    {"name": "Quintino Ramos", "email": "quintino@example.com", "password": "qui12345"},
    {"name": "Renata Cardoso", "email": "renata@example.com", "password": "ren12345"},
    {"name": "Samuel Teixeira", "email": "samuel@example.com", "password": "sam12345"},
    {"name": "Tatiane Vieira", "email": "tatiane@example.com", "password": "tat12345"},
    {"name": "Ulisses Correia", "email": "ulisses@example.com", "password": "uli12345"},
    {"name": "Vanessa Pinto", "email": "vanessa@example.com", "password": "van12345"},
    {"name": "Wagner Rocha", "email": "wagner@example.com", "password": "wag12345"},
    {"name": "Xenha Oliveira", "email": "xenha@example.com", "password": "xen12345"},
    {"name": "Yasmin Farias", "email": "yasmin@example.com", "password": "yas12345"},
    {"name": "Zara Moreira", "email": "zara@example.com", "password": "zara1234"},
]


def seed() -> None:
    """
    Initialize the database and insert dummy users, skipping duplicates.
    """
    print("Initializing database...")

    init_db()

    conn: DuckDBPyConnection = get_connection()
    repo: UserRepository = UserRepository(conn)

    created: int = 0
    skipped: int = 0

    for user in DUMMY_USERS:
        try:
            hashed: str = PWD_CONTEXT.hash(user["password"])
            result: dict[str, Any] = repo.create(
                name=user["name"],
                email=user["email"],
                hashed_password=hashed,
            )

            print(f"  Created: {result['name']} <{result['email']}> (id={result['id']})")

            created += 1
        except Exception as exc:
            print(f"  Skipped {user['email']}: {exc}")

            skipped += 1

    conn.close()

    print(f"\nDone. {created} user(s) created, {skipped} skipped.")


if __name__ == "__main__":
    seed()
