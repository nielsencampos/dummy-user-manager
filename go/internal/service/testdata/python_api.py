"""
The Python API's side of crossover_test.go: what one API makes must work in the other, on the same
database.

`make` creates a user and logs in, and prints the tokens. `check` takes what the Go API made, on
stdin, and uses it: the password, the access token and the refresh token. The database and the key
come from the environment, as in the real API.
"""

from __future__ import annotations

import sys
from json import dump, load
from typing import Any

from dummy_user_manager.core import load_auth_settings
from dummy_user_manager.db import Database, script_database
from dummy_user_manager.repositories import (
    InviteRepository,
    PersonalTokenRepository,
    RefreshTokenRepository,
    UserRepository,
)
from dummy_user_manager.schemas import TokenResponse, UserCreate, UserResponse
from dummy_user_manager.services import (
    AuthService,
    PersonalTokenService,
    TokenService,
    UserService,
)


def services() -> AuthService:
    """
    Put the real services on the database of DATABASE_URL.

    Returns:
        AuthService: The services.
    """
    database: Database = script_database()
    users: UserRepository = UserRepository(database)
    tokens: RefreshTokenRepository = RefreshTokenRepository(database)

    return AuthService(
        UserService(users, tokens, InviteRepository(database)),
        TokenService(load_auth_settings(), tokens),
        PersonalTokenService(PersonalTokenRepository(database), users),
    )


def main() -> None:
    """
    Run `make` or `check`.
    """
    auth: AuthService = services()
    given: dict[str, Any] = load(sys.stdin)

    if sys.argv[1] == "make":
        user: UserResponse = auth.users.create_user(
            UserCreate(name="Py Thon", email=given["email"], password=given["password"])
        )
        pair: TokenResponse = auth.login(given["email"], given["password"])

        dump(
            {"id": user.id, "access": pair.access_token, "refresh": pair.refresh_token}, sys.stdout
        )

        return

    assert auth.authenticate(given["access"]).user.id == given["id"]
    assert auth.refresh(given["refresh"]).access_token
    assert auth.login(given["email"], given["password"]).access_token

    print("ok")


if __name__ == "__main__":
    main()
