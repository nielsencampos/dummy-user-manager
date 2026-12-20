"""
Both APIs QA

Only with `--api both`: the Python and the Go API at the same time, on one database and with one
signing key. That is what a deploy has for a while when it changes from one to the other. What one
makes works in the other, and their locks hold each other back: each API has its own tests of the
races, but only here does one wait for the other's lock.

Each race runs twice, so that each API is once the one that comes late. A trigger makes the first
one's write slow, which leaves time for the second to arrive in the middle. Without it the Go API,
the faster one, is always done before the other starts, and its locks are never put to the test.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from time import sleep
from typing import Any, Final

from httpx2 import Client, Response
from pytest import FixtureRequest, fixture, mark

from dummy_user_manager.db import get_connection

from .conftest import (
    QA_REPORT,
    DatabaseServer,
    Server,
    api_command,
    api_settings,
    free_port,
    running,
)
from .report import QaReport

PASSWORD: Final[str] = "Sécret@123"  # an accent, so that both hash the same bytes
OTHER_PASSWORD: Final[str] = "Outra@1234"
TOKEN_LIMIT: Final[int] = 20
WRITE_SECONDS: Final[float] = 0.8  # how long a slow write takes
LATE_SECONDS: Final[float] = 0.2  # how long after the first request the second one leaves
ORDERS: Final[list[tuple[str, str]]] = [("Python", "Go"), ("Go", "Python")]


class Api:
    """
    One of the two APIs.
    """

    def __init__(self, server: Server) -> None:
        """
        Open a client to the API.

        Args:
            server (Server): The running API.
        """
        self.server: Server = server
        self.http: Client = Client(base_url=server.base_url, timeout=30)

    def call(self, method: str, path: str, token: str | None = None, **json: Any) -> Response:
        """
        Send a request.

        Args:
            method (str): The HTTP method.
            path (str): The path.
            token (str | None): The bearer token.
            **json (Any): The fields of the JSON body.

        Returns:
            Response: The answer.
        """
        headers: dict[str, str] = {"Authorization": f"Bearer {token}"} if token else {}

        return self.http.request(method, path, headers=headers, json=json or None)

    def login(self, email: str, password: str) -> Response:
        """
        Log in.

        Args:
            email (str): The email.
            password (str): The password.

        Returns:
            Response: The answer.
        """
        return self.http.post("/auth/token", data={"username": email, "password": password})

    def admin(self) -> str:
        """
        Log in as the first admin.

        Returns:
            str: The access token.
        """
        session: Response = self.login(self.server.admin_email, self.server.admin_password)

        return session.json()["access_token"]


Apis = dict[str, Api]


@fixture(scope="module")
def apis(
    request: FixtureRequest, tmp_path_factory: Any, database: DatabaseServer
) -> Iterator[Apis]:
    """
    Start both APIs with the same settings, the port aside.

    Args:
        request (FixtureRequest): pytest's request fixture.
        tmp_path_factory (Any): pytest's temporary directories.
        database (DatabaseServer): The migrated throwaway database.

    Yields:
        Apis: The two, by name.
    """
    workdir: Path = tmp_path_factory.mktemp("qa-both")
    settings: dict[str, str] = api_settings(database, free_port(), workdir / "logs")
    go_settings: dict[str, str] = {**settings, "PORT": str(free_port())}
    python: list[str] = api_command("python", request)
    go: list[str] = api_command("go", request)

    QA_REPORT.api = "Python (FastAPI) and Go, together"

    with (
        running(python, settings, workdir / "python.log") as python_server,
        running(go, go_settings, workdir / "go.log") as go_server,
    ):
        both: Apis = {"Python": Api(python_server), "Go": Api(go_server)}
        QA_REPORT.version = both["Python"].call("GET", "/openapi.json").json()["info"]["version"]

        yield both

        for api in both.values():
            api.http.close()


def create(api: Api, admin: str, email: str, **fields: str) -> str:
    """
    Create a user.

    Args:
        api (Api): The API to ask.
        admin (str): An admin's token.
        email (str): The email.
        **fields (str): The password or the role, when there is one.

    Returns:
        str: The user's id.
    """
    created: Response = api.call("POST", "/users", admin, name="Ana Lima", email=email, **fields)

    assert created.status_code == 201

    return created.json()["id"]


@contextmanager
def slow(database: DatabaseServer, event: str, table: str) -> Iterator[None]:
    """
    Make one kind of write slow until the end of the block.

    Args:
        database (DatabaseServer): The database.
        event (str): `INSERT` or `UPDATE`.
        table (str): The table.

    Yields:
        None: Control, while it is slow.
    """
    create: list[str]
    drop: str

    if database.url.startswith("mysql"):
        create = [
            f"CREATE TRIGGER slow_write BEFORE {event} ON {table} "
            f"FOR EACH ROW DO SLEEP({WRITE_SECONDS})"
        ]
        drop = "DROP TRIGGER slow_write"
    else:
        create = [
            "CREATE FUNCTION slow_write() RETURNS trigger LANGUAGE plpgsql AS "
            f"$$ BEGIN PERFORM pg_sleep({WRITE_SECONDS}); RETURN NEW; END $$",
            f"CREATE TRIGGER slow_write BEFORE {event} ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION slow_write()",
        ]
        drop = "DROP FUNCTION slow_write CASCADE"

    with get_connection(database.root_url) as connection:
        for statement in create:
            connection.execute(statement)

        try:
            yield
        finally:
            connection.execute(drop)


def one_after_the_other(
    first: Callable[[], Response], second: Callable[[], Response]
) -> tuple[Response, Response]:
    """
    Send a request, and another one while the first is still writing.

    Args:
        first (Callable[[], Response]): The first request.
        second (Callable[[], Response]): The one that comes late.

    Returns:
        tuple[Response, Response]: The answers, in the same order.
    """
    with ThreadPoolExecutor(2) as pool:
        early: Future[Response] = pool.submit(first)
        sleep(LATE_SECONDS)
        late: Future[Response] = pool.submit(second)

        assert not early.done(), "the first request ended before the second left"

        return early.result(), late.result()


@mark.parametrize(("maker", "user"), ORDERS)
def test_what_one_makes_works_in_the_other(
    apis: Apis, report: QaReport, maker: str, user: str
) -> None:
    """
    A password, an access, a refresh and a personal token and an invite, made by one and used in the
    other.

    Args:
        apis (Apis): The two APIs.
        report (QaReport): The QA report.
        maker (str): The API that makes them.
        user (str): The API that takes them.
    """
    report.section(f"Made by {maker}, used in {user}")

    here: Api = apis[maker]
    there: Api = apis[user]
    admin: str = here.admin()
    email: str = f"from.{maker.lower()}@example.com"
    pending: str = f"invited.by.{maker.lower()}@example.com"

    create(here, admin, email, password=PASSWORD)
    session: dict[str, Any] = here.login(email, PASSWORD).json()
    personal: str = here.call(
        "POST", "/users/me/tokens", session["access_token"], name="CI", scope="read"
    ).json()["token"]
    invite: str = here.call("POST", f"/users/{create(here, admin, pending)}/invite", admin).json()[
        "invite"
    ]

    access: Response = there.call("GET", "/users/me", session["access_token"])
    report.check("GET", "/users/me with the access token", access.status_code, 200)

    profile: Response = there.call("GET", "/users/me", personal)
    report.check("GET", "/users/me with the personal token", profile.status_code, 200)
    write: Response = there.call("PUT", "/users/me", personal, name="Ana Souza")
    report.check("PUT", "/users/me with it: its scope is read", write.status_code, 403)

    refreshed: Response = there.call(
        "POST", "/auth/refresh", refresh_token=session["refresh_token"]
    )
    report.check("POST", "/auth/refresh with the refresh token", refreshed.status_code, 200)

    report.check("POST", "/auth/token", there.login(email, PASSWORD).status_code, 200)

    accepted: Response = there.call("POST", "/auth/accept-invite", invite=invite, password=PASSWORD)
    report.check("POST", "/auth/accept-invite with the invite", accepted.status_code, 204)
    report.check(
        "POST",
        f"/auth/token in {maker}, with the password set in {user}",
        here.login(pending, PASSWORD).status_code,
        200,
    )


@mark.parametrize(("first", "second"), ORDERS)
def test_last_admin(
    apis: Apis, database: DatabaseServer, report: QaReport, first: str, second: str
) -> None:
    """
    Two admins inactivate each other at the same moment: one always stays.

    Args:
        apis (Apis): The two APIs.
        database (DatabaseServer): Their database.
        report (QaReport): The QA report.
        first (str): The API that gets the first request.
        second (str): The one that gets the other, meanwhile.
    """
    report.section(f"At once: the last admin, {first} first")

    here: Api = apis[first]
    there: Api = apis[second]
    email: str = f"admin.{first.lower()}@example.com"
    admin: str = here.admin()
    admin_id: str = here.call("GET", "/users/me", admin).json()["id"]
    other_id: str = create(here, admin, email, password=PASSWORD, role="admin")
    other: str = there.login(email, PASSWORD).json()["access_token"]

    with slow(database, "UPDATE", "users"):
        early, late = one_after_the_other(
            partial(here.call, "PATCH", f"/users/{other_id}/inactivate", admin),
            partial(there.call, "PATCH", f"/users/{admin_id}/inactivate", other),
        )

    report.check("PATCH", f"{first}: an admin inactivates the other", early.status_code, 200)
    report.check("PATCH", f"{second}: and the other way around", late.status_code, 409)


@mark.parametrize(("first", "second"), ORDERS)
def test_personal_token_limit(
    apis: Apis, database: DatabaseServer, report: QaReport, first: str, second: str
) -> None:
    """
    Two personal tokens at the same moment for a user with room for one.

    Args:
        apis (Apis): The two APIs.
        database (DatabaseServer): Their database.
        report (QaReport): The QA report.
        first (str): The API that gets the first request.
        second (str): The one that gets the other, meanwhile.
    """
    report.section(f"At once: the limit of personal tokens, {first} first")

    here: Api = apis[first]
    email: str = f"tokens.{first.lower()}@example.com"

    create(here, here.admin(), email, password=PASSWORD)
    token: str = here.login(email, PASSWORD).json()["access_token"]

    for _ in range(TOKEN_LIMIT - 1):
        assert here.call("POST", "/users/me/tokens", token, name="CI").status_code == 201

    with slow(database, "INSERT", "personal_access_tokens"):
        early, late = one_after_the_other(
            *(
                partial(apis[name].call, "POST", "/users/me/tokens", token, name="CI")
                for name in (first, second)
            )
        )

    stored: list[Any] = here.call("GET", "/users/me/tokens", token).json()["tokens"]

    report.check("POST", f"{first}: the last one that fits", early.status_code, 201)
    report.check(
        "POST", f"{second}: one too many", late.status_code, 409, f"{len(stored)} tokens stored"
    )
    assert len(stored) == TOKEN_LIMIT


@mark.parametrize(("first", "second"), ORDERS)
def test_one_invite(
    apis: Apis, database: DatabaseServer, report: QaReport, first: str, second: str
) -> None:
    """
    An invite accepted twice at the same moment sets one password. Both hash theirs before they lock
    anything, so either may be the one that gets it.

    Args:
        apis (Apis): The two APIs.
        database (DatabaseServer): Their database.
        report (QaReport): The QA report.
        first (str): The API that gets the first request.
        second (str): The one that gets the other, meanwhile.
    """
    report.section(f"At once: one invite, {first} first")

    here: Api = apis[first]
    admin: str = here.admin()
    email: str = f"invite.{first.lower()}@example.com"
    path: str = f"/users/{create(here, admin, email)}/invite"
    invite: str = here.call("POST", path, admin).json()["invite"]
    passwords: tuple[str, str] = (PASSWORD, OTHER_PASSWORD)

    with slow(database, "UPDATE", "users"):
        answers: tuple[Response, Response] = one_after_the_other(
            *(
                partial(
                    apis[name].call,
                    "POST",
                    "/auth/accept-invite",
                    invite=invite,
                    password=password,
                )
                for name, password in zip((first, second), passwords, strict=True)
            )
        )

    statuses: list[int] = [answer.status_code for answer in answers]
    logins: list[int] = [here.login(email, password).status_code for password in passwords]

    report.check(
        "POST",
        "/auth/accept-invite twice: one works",
        204 if sorted(statuses) == [204, 400] else 0,
        204,
    )
    report.check(
        "POST",
        "/auth/token with the password of that one only",
        200 if logins == [200 if status == 204 else 401 for status in statuses] else 0,
        200,
    )


@mark.parametrize(("first", "second"), ORDERS)
def test_one_refresh(
    apis: Apis, database: DatabaseServer, report: QaReport, first: str, second: str
) -> None:
    """
    A refresh token used twice at the same moment gives one pair, and the second use revokes it.

    Args:
        apis (Apis): The two APIs.
        database (DatabaseServer): Their database.
        report (QaReport): The QA report.
        first (str): The API that gets the first request.
        second (str): The one that gets the other, meanwhile.
    """
    report.section(f"At once: one refresh token, {first} first")

    here: Api = apis[first]
    email: str = f"refresh.{first.lower()}@example.com"

    create(here, here.admin(), email, password=PASSWORD)
    spent: str = here.login(email, PASSWORD).json()["refresh_token"]

    with slow(database, "INSERT", "refresh_tokens"):
        early, late = one_after_the_other(
            *(
                partial(apis[name].call, "POST", "/auth/refresh", refresh_token=spent)
                for name in (first, second)
            )
        )

    report.check("POST", f"{first}: /auth/refresh", early.status_code, 200)
    report.check("POST", f"{second}: the same token again", late.status_code, 401)

    after: Response = here.call(
        "POST", "/auth/refresh", refresh_token=early.json()["refresh_token"]
    )
    report.check("POST", "The new one is revoked too", after.status_code, 401)


@mark.parametrize(("first", "second"), ORDERS)
def test_ended_sessions(apis: Apis, report: QaReport, first: str, second: str) -> None:
    """
    A session that one API ended is only refused by the other, which leaves the next session alone;
    a token that one exchanged is still a reuse in the other.

    Args:
        apis (Apis): The two APIs.
        report (QaReport): The QA report.
        first (str): The API that ends the session, and exchanges the token.
        second (str): The one that gets the old tokens.
    """
    report.section(f"Sessions ended by {first}, old tokens in {second}")

    here: Api = apis[first]
    there: Api = apis[second]
    email: str = f"ended.{first.lower()}@example.com"
    new_password: str = "Novo@12345"

    create(here, here.admin(), email, password=PASSWORD)
    old: dict[str, Any] = here.login(email, PASSWORD).json()
    changed: Response = here.call(
        "PUT",
        "/users/me/password",
        old["access_token"],
        current_password=PASSWORD,
        new_password=new_password,
    )
    report.check("PUT", f"{first}: /users/me/password", changed.status_code, 204)

    spent: str = here.login(email, new_password).json()["refresh_token"]
    late: Response = there.call("POST", "/auth/refresh", refresh_token=old["refresh_token"])
    report.check("POST", f"{second}: a token from before it", late.status_code, 401)

    renewed: Response = here.call("POST", "/auth/refresh", refresh_token=spent)
    report.check("POST", "The session from after it goes on", renewed.status_code, 200)

    reuse: Response = there.call("POST", "/auth/refresh", refresh_token=spent)
    report.check("POST", f"{second}: the exchanged token again", reuse.status_code, 401)

    after: Response = here.call(
        "POST", "/auth/refresh", refresh_token=renewed.json()["refresh_token"]
    )
    report.check("POST", "That one ended the session", after.status_code, 401)
