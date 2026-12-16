"""
The Python API's side of crossover_test.go: what one API makes must work in the other, on the same
database.

`make` creates a user who logs in and makes a personal token, and another one with an invite, and
prints the tokens and the invite. `check` takes what the Go API made, on stdin, and uses all of it.
The database and the key come from the environment, as in the real API.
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
from dummy_user_manager.schemas import (
    InviteAccept,
    PersonalTokenCreate,
    TokenResponse,
    TokenScope,
    UserCreate,
    UserResponse,
)
from dummy_user_manager.services import (
    AuthService,
    Identity,
    InviteService,
    PersonalTokenService,
    TokenService,
    UserService,
)


def services() -> tuple[AuthService, InviteService]:
    """
    Put the real services on the database of DATABASE_URL.

    Returns:
        tuple[AuthService, InviteService]: The services.
    """
    database: Database = script_database()
    users: UserRepository = UserRepository(database)
    tokens: RefreshTokenRepository = RefreshTokenRepository(database)
    invites: InviteRepository = InviteRepository(database)
    user_service: UserService = UserService(users, tokens, invites)
    auth: AuthService = AuthService(
        user_service,
        TokenService(load_auth_settings(), tokens),
        PersonalTokenService(PersonalTokenRepository(database), users),
    )

    return auth, InviteService(user_service, invites)


def main() -> None:
    """
    Run `make` or `check`.
    """
    auth: AuthService
    invites: InviteService
    auth, invites = services()
    given: dict[str, Any] = load(sys.stdin)

    if sys.argv[1] == "make":
        user: UserResponse = auth.users.create_user(
            UserCreate(name="Py Thon", email=given["email"], password=given["password"])
        )
        pair: TokenResponse = auth.login(given["email"], given["password"])
        invited: UserResponse = auth.users.create_user(
            UserCreate(name="Py Thon", email=given["invited_email"])
        )

        dump(
            {
                "id": user.id,
                "access": pair.access_token,
                "refresh": pair.refresh_token,
                "personal": auth.personal_tokens.create(
                    user.id, PersonalTokenCreate(name="CI", scope=TokenScope.READ_WRITE)
                ).token,
                "invite": invites.create(invited.id).invite,
            },
            sys.stdout,
        )

        return

    assert auth.authenticate(given["access"]).user.id == given["id"]
    assert auth.refresh(given["refresh"]).access_token
    assert auth.login(given["email"], given["password"]).access_token

    identity: Identity = auth.authenticate(given["personal"])

    assert (identity.user.id, identity.scope) == (given["id"], TokenScope.READ_WRITE)

    invites.accept(InviteAccept(invite=given["invite"], password=given["password"]))

    assert auth.login(given["invited_email"], given["password"]).access_token

    print("ok")


if __name__ == "__main__":
    main()
