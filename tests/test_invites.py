"""
Invite Tests

Users created without a password (pending) and the invites with which they set one: who may create
and accept an invite, what ends the pending state, the last usable admin, and the races between an
invite and the other changes of its user.

As in test_concurrency.py, the races are staged: one side runs inside the other's bcrypt hash, or
holds its locks until the other is seen waiting.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any, Final

from bcrypt import gensalt
from fastapi.testclient import TestClient
from httpx2 import Response
from loguru import logger
from pytest import MonkeyPatch, fixture, mark, raises

from dummy_user_manager.core import (
    InvalidCredentialsError,
    InvalidInviteError,
    LastAdminError,
    UserBlockedError,
    UserInactiveError,
    UserNotFoundError,
    UserNotPendingError,
)
from dummy_user_manager.db import Connection
from dummy_user_manager.repositories import InviteRepository
from dummy_user_manager.schemas import InviteAccept, Role, UserCreate, UserResponse, UserUpdate
from dummy_user_manager.services import AuthService, InviteService, UserService, user_service

from .conftest import (
    ADMIN_PASSWORD,
    BREACHED_PASSWORD,
    USER_PASSWORD,
    Clock,
    PwnedRange,
    same,
)
from .test_concurrency import Attempt, other

__all__ = ["other"]  # a fixture: another request's services, on their own connection

ACCEPT: Final[str] = "/auth/accept-invite"
NEW_PASSWORD: Final[str] = "Novo@12345"
UNKNOWN_ID: Final[str] = "00000000-0000-4000-8000-000000000000"
UNKNOWN_INVITE: Final[str] = "dum_inv_" + "x" * 43


def accepting(invite: str, password: str = NEW_PASSWORD) -> InviteAccept:
    """
    Build the payload that accepts an invite.

    Args:
        invite (str): The invite.
        password (str): The new password.

    Returns:
        InviteAccept: The payload.
    """
    return InviteAccept(invite=invite, password=password)


def admin_headers(client: TestClient) -> dict[str, str]:
    """
    Log the `admin` fixture in through the API.

    Args:
        client (TestClient): The test client.

    Returns:
        dict[str, str]: The Authorization header.
    """
    response: Response = client.post(
        "/auth/token", data={"username": "admin@example.com", "password": ADMIN_PASSWORD}
    )

    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@fixture()
def pending_admin(service: UserService) -> UserResponse:
    """
    An admin created without a password.

    Args:
        service (UserService): User service fixture.

    Returns:
        UserResponse: The admin.
    """
    return service.create_user(
        UserCreate(name="Otto Admin", email="otto@example.com", role=Role.ADMIN)
    )


@fixture()
def other_invites(other: AuthService, clock: Clock) -> InviteService:  # noqa: F811
    """
    Another request's InviteService, on its own connection.

    Args:
        other (AuthService): The other request's services.
        clock (Clock): The movable clock, shared with the first request.

    Returns:
        InviteService: The service.
    """
    return InviteService(other.users, InviteRepository(other.users.repository.database), clock)


@fixture()
def after_hash(monkeypatch: MonkeyPatch) -> list[Callable[[], Any]]:
    """
    What other requests do right after the next bcrypt hash, before it is stored.

    Args:
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

    Returns:
        list[Callable[[], Any]]: The calls to make, emptied by the first hash.
    """
    calls: list[Callable[[], Any]] = []
    real_hashpw: Callable[[bytes, bytes], bytes] = user_service.hashpw

    def hashpw(password: bytes, salt: bytes) -> bytes:
        """
        Hash the password, then let the other requests run.

        Args:
            password (bytes): The password.
            salt (bytes): The salt.

        Returns:
            bytes: The real hash.
        """
        result: bytes = real_hashpw(password, salt)

        while calls:
            calls.pop(0)()

        return result

    monkeypatch.setattr(user_service, "hashpw", hashpw)

    return calls


class TestPendingUser:
    """
    Tests for a user created without a password.
    """

    def test_wrong_passwords_do_not_block(
        self, service: UserService, pending: UserResponse, monkeypatch: MonkeyPatch
    ) -> None:
        """
        Every login is the usual 401, and none counts: whoever knows the email could otherwise
        block the user before they accept the invite.
        """
        monkeypatch.setenv("MAX_LOGIN_ATTEMPTS", "1")

        for _ in range(2):
            with raises(InvalidCredentialsError):
                service.login(pending.email, NEW_PASSWORD, same)

        stored: dict[str, Any] = service.repository.get_by_id(pending.id)

        assert pending.is_pending
        assert (stored["is_blocked"], stored["failed_login_attempts"]) == (False, 0)

    def test_each_one_has_a_secret_of_its_own(
        self, service: UserService, monkeypatch: MonkeyPatch
    ) -> None:
        """
        The stored hashes are real bcrypt hashes, at the real cost, which 3.x pods can check too,
        and not the same one twice.
        """
        monkeypatch.setattr(user_service, "gensalt", gensalt)

        created: list[UserResponse] = [
            service.create_user(UserCreate(name="Pia Nunes", email=email))
            for email in ("pia@example.com", "otto@example.com")
        ]
        hashes: set[str] = {service.repository.get_by_id(user.id)["password"] for user in created}

        assert len(hashes) == 2
        assert all(hashed.startswith("$2b$12$") for hashed in hashes)

    @mark.parametrize("form", ["{}", "urn:uuid:{}"])
    def test_password_set_by_an_admin(
        self,
        service: UserService,
        invite_service: InviteService,
        pending: UserResponse,
        form: str,
    ) -> None:
        """
        A password set through the update ends the pending state and cancels the invite, however the
        ID is spelled. Any other update does neither.
        """
        user_id: str = form.format(pending.id)
        first: str = invite_service.create(pending.id).invite

        assert service.update_user(user_id, UserUpdate(name="Pia Lima")).is_pending
        assert invite_service.repository.get(sha256(first.encode()).hexdigest()) is not None
        assert not service.update_user(user_id, UserUpdate(password=USER_PASSWORD)).is_pending

        with raises(InvalidInviteError):
            invite_service.accept(accepting(first))

        assert service.login(pending.email, USER_PASSWORD, same).id == pending.id

    def test_inactivating_cancels_the_invite(
        self, service: UserService, invite_service: InviteService, pending: UserResponse
    ) -> None:
        """
        The invite does not come back with the user: after a reactivation they need a new one.
        """
        first: str = invite_service.create(pending.id).invite

        service.inactivate_user(pending.id)

        assert service.reactivate_user(pending.id).is_pending

        with raises(InvalidInviteError):
            invite_service.accept(accepting(first))

        invite_service.accept(accepting(invite_service.create(pending.id).invite))

    def test_deleting_takes_the_invite_along(
        self,
        service: UserService,
        invite_service: InviteService,
        pending: UserResponse,
        db: Connection,
    ) -> None:
        """
        No invite outlives its user.
        """
        invite_service.create(pending.id)
        service.delete_user(pending.id)

        assert db.execute("SELECT COUNT(1) FROM user_invites").fetchone() == (0,)


class TestInvites:
    """
    Tests for creating and accepting an invite, on a clock the test moves.
    """

    def test_accept(
        self,
        service: UserService,
        invite_service: InviteService,
        pending: UserResponse,
        db: Connection,
        clock: Clock,
    ) -> None:
        """
        The invite sets the password once, up to 24 hours later. Only its hash is stored.
        """
        created: str = invite_service.create(pending.id).invite
        rows: str = str(db.execute("SELECT * FROM user_invites").fetchall())

        assert created.startswith("dum_inv_")
        assert len(created) == len(UNKNOWN_INVITE)
        assert created not in rows
        assert sha256(created.encode()).hexdigest() in rows

        clock.advance(hours=24, seconds=-1)
        invite_service.accept(accepting(created))

        assert not service.login(pending.email, NEW_PASSWORD, same).is_pending

        with raises(InvalidInviteError):
            invite_service.accept(accepting(created, USER_PASSWORD))

        assert service.login(pending.email, NEW_PASSWORD, same).id == pending.id

    @mark.parametrize("state", ["unknown", "expired", "replaced", "blocked"])
    def test_unusable_invite(
        self,
        service: UserService,
        invite_service: InviteService,
        pending: UserResponse,
        clock: Clock,
        state: str,
    ) -> None:
        """
        Every invite that does not work raises the same message and leaves the user pending.
        """
        invite: str = invite_service.create(pending.id).invite

        if state == "unknown":
            invite = UNKNOWN_INVITE
        elif state == "expired":
            clock.advance(hours=24)
        elif state == "replaced":
            invite_service.create(pending.id)
        else:
            service.repository.block(pending.id)

        with raises(InvalidInviteError) as error:
            invite_service.accept(accepting(invite))

        assert str(error.value) == "Invalid or expired invite."
        assert invite not in error.value.reason
        assert service.get_user(pending.id).is_pending

    def test_expires_during_the_hash(
        self,
        service: UserService,
        invite_service: InviteService,
        pending: UserResponse,
        clock: Clock,
        after_hash: list[Callable[[], Any]],
    ) -> None:
        """
        The expiration is checked again under the lock.
        """
        invite: str = invite_service.create(pending.id).invite
        after_hash.append(lambda: clock.advance(hours=24))

        with raises(InvalidInviteError):
            invite_service.accept(accepting(invite))

        assert service.get_user(pending.id).is_pending

    def test_a_block_does_not_spend_the_invite(
        self, service: UserService, invite_service: InviteService, pending: UserResponse
    ) -> None:
        """
        An invite never lifts a block (only a 3.x pod blocks a pending user), and works once an
        admin does.
        """
        invite: str = invite_service.create(pending.id).invite

        service.repository.block(pending.id)

        with raises(InvalidInviteError):
            invite_service.accept(accepting(invite))

        service.unblock_user(pending.id)
        invite_service.accept(accepting(invite))

        assert service.login(pending.email, NEW_PASSWORD, same).id == pending.id

    def test_create_is_for_a_pending_user_who_could_accept(
        self,
        service: UserService,
        invite_service: InviteService,
        user: UserResponse,
        pending: UserResponse,
    ) -> None:
        """
        A user with a password, a blocked or inactive one and an unknown one get no invite.
        """
        with raises(UserNotPendingError):
            invite_service.create(user.id)

        with raises(UserNotFoundError):
            invite_service.create(UNKNOWN_ID)

        service.repository.block(pending.id)

        with raises(UserBlockedError):
            invite_service.create(pending.id)

        service.unblock_user(pending.id)
        service.inactivate_user(pending.id)

        with raises(UserInactiveError):
            invite_service.create(pending.id)

    def test_accepting_revokes_the_refresh_tokens(
        self,
        auth_service: AuthService,
        invite_service: InviteService,
        pending: UserResponse,
        db: Connection,
    ) -> None:
        """
        Like any new password. A pending user only has a session if a 3.x pod, which does not end
        the pending state, set a password for them.
        """
        auth_service.tokens.issue_pair(pending)
        invite_service.accept(accepting(invite_service.create(pending.id).invite))

        assert db.execute("SELECT revoked_at IS NOT NULL FROM refresh_tokens").fetchall() == [
            (True,)
        ]


class TestRaces:
    """
    Tests for an invite whose user, or who itself, changes while it is being accepted.
    """

    @mark.parametrize("change", ["accept", "update", "replace", "inactivate", "delete"])
    def test_changed_during_the_hash(
        self,
        service: UserService,
        invite_service: InviteService,
        other: AuthService,  # noqa: F811
        other_invites: InviteService,
        pending: UserResponse,
        after_hash: list[Callable[[], Any]],
        change: str,
    ) -> None:
        """
        An invite that was good before the hash is checked again after it: another request that
        accepted it, set the password, replaced it or removed the user's access wins.
        """
        invite: str = invite_service.create(pending.id).invite
        changes: dict[str, Callable[[], Any]] = {
            "accept": lambda: other_invites.accept(accepting(invite, USER_PASSWORD)),
            "update": lambda: other.users.update_user(
                pending.id, UserUpdate(password=USER_PASSWORD)
            ),
            "replace": lambda: other_invites.create(pending.id),
            "inactivate": lambda: other.users.inactivate_user(pending.id),
            "delete": lambda: other.users.delete_user(pending.id),
        }
        after_hash.append(changes[change])

        with raises(InvalidInviteError):
            invite_service.accept(accepting(invite))

        if change in {"accept", "update"}:
            assert service.login(pending.email, USER_PASSWORD, same).id == pending.id

    def test_accept_waits_for_a_password_change_in_progress(
        self,
        service: UserService,
        invite_service: InviteService,
        other_invites: InviteService,
        pending: UserResponse,
    ) -> None:
        """
        An invite accepted while an admin's password is being stored (user written, invite not
        cancelled yet) waits for it and is refused. Without the lock on the user's row it would
        take the invite first, and the two would wait for each other.
        """
        invite: str = invite_service.create(pending.id).invite

        with service.repository.transaction():
            service.repository.update(pending.id, {"password": "admin-hash", "is_pending": False})

            accept: Attempt = Attempt(lambda: other_invites.accept(accepting(invite)))

            assert accept.is_waiting()

            service.invites.delete(pending.id)

        assert accept.finish() == "InvalidInviteError"
        assert service.repository.get_by_id(pending.id)["password"] == "admin-hash"

    def test_the_same_invite_twice_at_once(
        self,
        service: UserService,
        invite_service: InviteService,
        other_invites: InviteService,
        pending: UserResponse,
    ) -> None:
        """
        Of two requests with the same invite only one sets a password: the other waits, then finds
        the invite spent.
        """
        invite: str = invite_service.create(pending.id).invite

        with service.repository.transaction():
            invite_service.accept(accepting(invite))

            second: Attempt = Attempt(
                lambda: other_invites.accept(accepting(invite, USER_PASSWORD))
            )

            assert second.is_waiting()

        assert second.finish() == "InvalidInviteError"
        assert service.login(pending.email, NEW_PASSWORD, same).id == pending.id

    def test_create_waits_for_an_accept_in_progress(
        self,
        service: UserService,
        invite_service: InviteService,
        other_invites: InviteService,
        pending: UserResponse,
        db: Connection,
    ) -> None:
        """
        An invite asked for while the previous one is being accepted is refused: the user has a
        password by then. Without the lock it would leave a live invite for them.
        """
        invite: str = invite_service.create(pending.id).invite

        with service.repository.transaction():
            invite_service.accept(accepting(invite))

            create: Attempt = Attempt(lambda: other_invites.create(pending.id))

            assert create.is_waiting()

        assert create.finish() == "UserNotPendingError"
        assert db.execute("SELECT COUNT(1) FROM user_invites").fetchone() == (0,)

    @mark.parametrize("step", ["consume", "replace"])
    def test_a_password_change_waits_for_the_invite(
        self,
        service: UserService,
        invite_service: InviteService,
        other: AuthService,  # noqa: F811
        pending: UserResponse,
        db: Connection,
        monkeypatch: MonkeyPatch,
        step: str,
    ) -> None:
        """
        An admin's password that lands while an invite is being accepted or created waits for it,
        then wins: it replaces the accepted password, or cancels the new invite. Without the
        transaction the lock would end with the statement that takes it.
        """
        invite: str = invite_service.create(pending.id).invite
        real: Callable[..., Any] = getattr(invite_service.repository, step)
        changes: list[Attempt] = []

        def change_then(*arguments: Any) -> Any:
            """
            Start the admin's change, see it wait, then go on.

            Args:
                *arguments (Any): The call's arguments.

            Returns:
                Any: What the real method returns.
            """
            changes.append(
                Attempt(
                    lambda: other.users.update_user(pending.id, UserUpdate(password=USER_PASSWORD))
                )
            )

            assert changes[0].is_waiting()

            return real(*arguments)

        monkeypatch.setattr(invite_service.repository, step, change_then)

        if step == "consume":
            invite_service.accept(accepting(invite))
        else:
            invite_service.create(pending.id)

        assert changes[0].finish() == "ok"
        assert db.execute("SELECT COUNT(1) FROM user_invites").fetchone() == (0,)
        assert service.login(pending.email, USER_PASSWORD, same).id == pending.id


class TestLastUsableAdmin:
    """
    Tests for an admin who has yet to set a password, next to the last one who can log in.
    """

    @staticmethod
    def removal(users: UserService, action: str) -> Callable[[str], Any]:
        """
        Return one of the ways of removing an admin.

        Args:
            users (UserService): The service that does it.
            action (str): `inactivate`, `delete` or `demote`.

        Returns:
            Callable[[str], Any]: The call, which takes the admin's ID.
        """
        return {
            "inactivate": users.inactivate_user,
            "delete": users.delete_user,
            "demote": lambda user_id: users.update_user(user_id, UserUpdate(role=Role.USER)),
        }[action]

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_a_pending_admin_does_not_count(
        self, service: UserService, admin: UserResponse, pending_admin: UserResponse, action: str
    ) -> None:
        """
        The only admin who can log in cannot be removed; the pending one can.
        """
        with raises(LastAdminError):
            self.removal(service, action)(admin.id)

        self.removal(service, action)(pending_admin.id)

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_a_pending_admin_is_not_the_last(
        self, service: UserService, pending_admin: UserResponse, action: str
    ) -> None:
        """
        With no admin who can log in, a pending one is not the last one who can either, and can go.
        """
        self.removal(service, action)(pending_admin.id)

    def test_a_pending_admin_does_not_allow_a_block(
        self,
        service: UserService,
        admin: UserResponse,
        pending_admin: UserResponse,
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        Wrong passwords do not block the only admin who can log in.
        """
        monkeypatch.setenv("MAX_LOGIN_ATTEMPTS", "1")

        with raises(InvalidCredentialsError):
            service.login(admin.email, "Wrong@1234", same)

        assert not service.get_user(admin.id).is_blocked

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_removed_while_the_other_accepts(
        self,
        engine: str,
        service: UserService,
        invite_service: InviteService,
        other: AuthService,  # noqa: F811
        admin: UserResponse,
        pending_admin: UserResponse,
        action: str,
    ) -> None:
        """
        Until the pending admin's password is committed, the other one is still the last and cannot
        be removed: that password could be undone. After it, they can.

        PostgreSQL does not see the new password yet and refuses at once. MySQL waits to know
        whether it is committed, and then answers.
        """
        invite: str = invite_service.create(pending_admin.id).invite

        with service.repository.transaction():
            invite_service.accept(accepting(invite))

            removal: Attempt = Attempt(lambda: self.removal(other.users, action)(admin.id))

            assert removal.is_waiting() is (engine == "mysql")

        assert removal.finish() == ("ok" if engine == "mysql" else "LastAdminError")

        if engine == "postgresql":
            self.removal(other.users, action)(admin.id)

        with raises(LastAdminError):
            self.removal(other.users, action)(pending_admin.id)

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_removed_while_an_accept_is_undone(
        self,
        service: UserService,
        invite_service: InviteService,
        other: AuthService,  # noqa: F811
        admin: UserResponse,
        pending_admin: UserResponse,
        action: str,
    ) -> None:
        """
        When the pending admin's password ends up undone, the other one is the last, however long
        the removal waited to know.
        """
        invite: str = invite_service.create(pending_admin.id).invite
        removals: list[Attempt] = []

        with raises(RuntimeError), service.repository.transaction():
            invite_service.accept(accepting(invite))
            removals.append(Attempt(lambda: self.removal(other.users, action)(admin.id)))
            removals[0].is_waiting()

            raise RuntimeError("undo")

        assert removals[0].finish() == "LastAdminError"

    @mark.parametrize("action", ["inactivate", "delete", "demote"])
    def test_the_one_accepting_is_removed(
        self,
        service: UserService,
        invite_service: InviteService,
        other: AuthService,  # noqa: F811
        admin: UserResponse,
        pending_admin: UserResponse,
        action: str,
    ) -> None:
        """
        An admin removed while they accept their invite was not among the usable admins when those
        were locked, and is usable when their own row is. The other one is still there, so the
        removal goes through.
        """
        invite: str = invite_service.create(pending_admin.id).invite

        with service.repository.transaction():
            invite_service.accept(accepting(invite))

            removal: Attempt = Attempt(lambda: self.removal(other.users, action)(pending_admin.id))

            assert removal.is_waiting()

        assert removal.finish() == "ok"


class TestRoutes:
    """
    Tests for the HTTP layer.
    """

    def test_the_whole_flow(self, client: TestClient, admin: UserResponse) -> None:
        """
        An admin creates a user with no password, asks for the invite and hands it over; the user
        sets a password and logs in.
        """
        headers: dict[str, str] = admin_headers(client)
        created: Response = client.post(
            "/users", json={"name": "Pia Nunes", "email": "pia@example.com"}, headers=headers
        )

        assert created.status_code == 201
        assert created.json()["is_pending"] is True
        assert "invite" not in created.text

        path: str = f"/users/{created.json()['id']}"
        invite: Response = client.post(f"{path}/invite", headers=headers)
        lifetime: timedelta = datetime.fromisoformat(invite.json()["expires_at"]) - datetime.now(
            UTC
        )

        assert invite.status_code == 201
        assert invite.headers["cache-control"] == "no-store"
        assert timedelta(hours=23, minutes=59) < lifetime <= timedelta(hours=24)

        accepted: Response = client.post(
            ACCEPT, json={"invite": invite.json()["invite"], "password": NEW_PASSWORD}
        )

        assert accepted.status_code == 204
        assert accepted.headers["cache-control"] == "no-store"
        assert client.get(path, headers=headers).json()["is_pending"] is False
        assert client.post(f"{path}/invite", headers=headers).status_code == 409

        login: Response = client.post(
            "/auth/token", data={"username": "pia@example.com", "password": NEW_PASSWORD}
        )

        assert login.status_code == 200

    @mark.parametrize("password", [{}, {"password": None}, {"password": USER_PASSWORD}])
    def test_password_is_optional(
        self, client: TestClient, admin: UserResponse, password: dict[str, Any]
    ) -> None:
        """
        No password and a null one both make the user pending; one that is sent works as before.
        """
        response: Response = client.post(
            "/users",
            json={"name": "Pia Nunes", "email": "pia@example.com", **password},
            headers=admin_headers(client),
        )

        assert response.status_code == 201
        assert response.json()["is_pending"] is (password.get("password") is None)

    def test_create_errors(
        self, client: TestClient, admin: UserResponse, user: UserResponse, pending: UserResponse
    ) -> None:
        """
        An unknown user is a 404, one with a password or without access a 409, and only an admin
        may ask.
        """
        headers: dict[str, str] = admin_headers(client)

        assert client.post(f"/users/{UNKNOWN_ID}/invite", headers=headers).status_code == 404
        assert client.post("/users/not-a-uuid/invite", headers=headers).status_code == 404
        assert client.post(f"/users/{user.id}/invite", headers=headers).status_code == 409
        assert client.post(f"/users/{pending.id}/invite").status_code == 401

        client.patch(f"/users/{pending.id}/inactivate", headers=headers)

        assert client.post(f"/users/{pending.id}/invite", headers=headers).status_code == 409

        login: Response = client.post(
            "/auth/token", data={"username": user.email, "password": USER_PASSWORD}
        )
        theirs: dict[str, str] = {"Authorization": f"Bearer {login.json()['access_token']}"}

        assert client.post(f"/users/{pending.id}/invite", headers=theirs).status_code == 403

    def test_every_unusable_invite_gets_the_same_answer(
        self,
        client: TestClient,
        invite_service: InviteService,
        service: UserService,
        pending: UserResponse,
        pwned_range: PwnedRange,
        clock: Clock,
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        Unknown, malformed, expired, replaced, used and cancelled invites answer alike, and cost
        neither a hash nor a call to Pwned Passwords.
        """
        clock.current = datetime.now(UTC)  # the app's clock is the real one
        invites: list[str] = [UNKNOWN_INVITE, "", "garbage\x00"]
        invites.append(invite_service.create(pending.id).invite)  # replaced
        invites.append(invite_service.create(pending.id).invite)  # used
        invite_service.accept(accepting(invites[-1]))

        for email in ("rui@example.com", "eva@example.com"):
            user: UserResponse = service.create_user(UserCreate(name="Rui Lima", email=email))
            clock.current = datetime.now(UTC) - timedelta(days="rui" in email)
            invites.append(invite_service.create(user.id).invite)  # expired, then cancelled

        service.inactivate_user(user.id)
        monkeypatch.delattr(user_service, "hashpw")

        answers: list[Response] = [
            client.post(ACCEPT, json={"invite": invite, "password": NEW_PASSWORD})
            for invite in invites
        ]

        assert {answer.status_code for answer in answers} == {400}
        assert {answer.text for answer in answers} == {'{"detail":"Invalid or expired invite."}'}
        assert pwned_range.requests == []

    def test_a_refused_password_does_not_spend_the_invite(
        self,
        client: TestClient,
        invite_service: InviteService,
        pending: UserResponse,
        clock: Clock,
    ) -> None:
        """
        A weak password and a breached one are a 422, and the invite still works afterwards.
        """
        clock.current = datetime.now(UTC)
        invite: str = invite_service.create(pending.id).invite

        for password, status_code in (
            ("weak", 422),
            ("weakweakweak", 422),
            (BREACHED_PASSWORD, 422),
            (NEW_PASSWORD, 204),
        ):
            response: Response = client.post(ACCEPT, json={"invite": invite, "password": password})

            assert response.status_code == status_code

    def test_nothing_secret_in_the_log(self, client: TestClient, admin: UserResponse) -> None:
        """
        Creating, refusing and accepting an invite logs neither it, its hash nor the password.
        """
        messages: list[str] = []
        sink: int = logger.add(messages.append, level="TRACE")

        try:
            headers: dict[str, str] = admin_headers(client)
            user_id: str = client.post(
                "/users", json={"name": "Pia Nunes", "email": "pia@example.com"}, headers=headers
            ).json()["id"]
            invite: str = client.post(f"/users/{user_id}/invite", headers=headers).json()["invite"]

            for password in (BREACHED_PASSWORD, NEW_PASSWORD, NEW_PASSWORD):
                client.post(ACCEPT, json={"invite": invite, "password": password})
        finally:
            logger.remove(sink)

        log: str = "".join(messages)

        assert "Invite created" in log
        assert "Password set with an invite" in log
        assert "Rejected invite" in log

        for secret in (
            invite,
            sha256(invite.encode()).hexdigest(),
            BREACHED_PASSWORD,
            NEW_PASSWORD,
        ):
            assert secret not in log
