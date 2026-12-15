"""
MCP Write Tools Tests

The tools that change users, driven like the read-only ones in test_mcp_server.py, with a client
that answers the confirmation as a person would. Both ways the protocol has to ask are covered: in
the middle of the call (up to 2025-11-25, "legacy") and by repeating it (2026-07-28, "auto").
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from hashlib import sha256
from json import dumps
from typing import Any, Final, Literal

from anyio import run
from fastapi.testclient import TestClient
from httpx2 import ConnectError, MockTransport, ReadTimeout, Request, Response
from loguru import logger
from mcp import Client
from mcp.types import CallToolResult, ElicitResult
from psycopg import Connection
from pytest import LogCaptureFixture, fixture, mark

from dummy_user_manager.db import Database
from dummy_user_manager.mcp_server import ApiClient, build_server
from dummy_user_manager.schemas import Role, TokenScope, UserResponse, UserUpdate
from dummy_user_manager.services import UserService

from .conftest import ADMIN_PASSWORD, USER_PASSWORD
from .test_mcp_server import (
    TOOLS,
    UNKNOWN_TOKEN,
    USER_FIELDS,
    RecordingTransport,
    error_text,
    make_api,
    make_token,
)

Mode = Literal["auto", "legacy"]
MODES: Final[tuple[Mode, ...]] = ("auto", "legacy")
NEW_EMAIL: Final[str] = "nova@example.com"
NEW_USER: Final[dict[str, str]] = {"name": "Caio Lima", "email": "caio@example.com"}
# Each tool's arguments, the user's id aside, and its annotations: destructive, idempotent.
WRITE_TOOLS: Final[dict[str, tuple[set[str], bool, bool]]] = {
    "create_user": ({"name", "email"}, False, False),
    "update_user": ({"user_id", "name", "email"}, True, True),
    "reactivate_user": ({"user_id"}, False, True),
    "inactivate_user": ({"user_id"}, True, True),
    "change_user_role": ({"user_id", "role"}, True, True),
}
# The calls that ask, with the API request each one makes after a yes.
ASKING: Final[dict[str, tuple[dict[str, Any], str]]] = {
    "update_user": ({"email": NEW_EMAIL}, "PUT /users/{id}"),
    "reactivate_user": ({}, "PATCH /users/{id}/reactivate"),
    "inactivate_user": ({}, "PATCH /users/{id}/inactivate"),
    "change_user_role": ({"role": "admin"}, "PUT /users/{id}"),
}


class Person:
    """
    Answers the confirmation, and records each question.
    """

    def __init__(
        self,
        action: Literal["accept", "decline", "cancel"] = "accept",
        sends_form: bool = True,
        meanwhile: Callable[[], Any] | None = None,
    ) -> None:
        """
        Initialize the person.

        Args:
            action (Literal["accept", "decline", "cancel"]): What they do with the form.
            sends_form (bool): Whether the host sends the form, empty, with an accept.
            meanwhile (Callable[[], Any] | None): Something that happens once, while the first
                question is open.
        """
        self.action: Literal["accept", "decline", "cancel"] = action
        self.sends_form: bool = sends_form
        self.meanwhile: Callable[[], Any] | None = meanwhile
        self.questions: list[str] = []

    async def __call__(self, context: Any, params: Any) -> ElicitResult:
        """
        Answer one question.

        Args:
            context (Any): The client's context.
            params (Any): The question and its form.

        Returns:
            ElicitResult: The answer.
        """
        self.questions.append(params.message)

        if self.meanwhile is not None:
            self.meanwhile()
            self.meanwhile = None

        assert params.requested_schema["properties"] == {}

        content: Any = {} if self.action == "accept" and self.sends_form else None

        return ElicitResult(action=self.action, content=content)


def drive(
    api: ApiClient,
    scenario: Callable[[Client], Awaitable[Any]],
    person: Person | None = None,
    mode: Mode = "auto",
) -> Any:
    """
    Connect an in-process MCP client to a server on `api`, run the scenario, then close both.

    Args:
        api (ApiClient): The API client the server uses.
        scenario (Callable[[Client], Awaitable[Any]]): What to do with the MCP client.
        person (Person | None): Who answers the confirmation; None is a host that cannot ask.
        mode (Mode): The protocol: the newest, or the one before it.

    Returns:
        Any: What the scenario returns.
    """

    async def main() -> Any:
        """
        Run the scenario inside the client's context.

        Returns:
            Any: What the scenario returns.
        """
        try:
            async with Client(build_server(api), mode=mode, elicitation_callback=person) as mcp:
                return await scenario(mcp)
        finally:
            await api.aclose()

    return run(main)


def call(
    api: ApiClient,
    tool: str,
    arguments: dict[str, Any],
    person: Person | None = None,
    mode: Mode = "auto",
) -> CallToolResult:
    """
    Call one tool and return its result.

    Args:
        api (ApiClient): The API client the server uses.
        tool (str): The tool's name.
        arguments (dict[str, Any]): The tool's arguments.
        person (Person | None): Who answers the confirmation; None is a host that cannot ask.
        mode (Mode): The protocol.

    Returns:
        CallToolResult: The result.
    """
    return drive(api, lambda mcp: mcp.call_tool(tool, arguments), person, mode)


def tool_names(api: ApiClient) -> set[str]:
    """
    List the tools once.

    Args:
        api (ApiClient): The API client the server uses.

    Returns:
        set[str]: Their names.
    """
    return {tool.name for tool in drive(api, lambda mcp: mcp.list_tools()).tools}


def rows(db: Connection[Any]) -> list[Any]:
    """
    Read what the tools can change, to prove that something did or did not.

    Args:
        db (Connection[Any]): The test connection.

    Returns:
        list[Any]: A row per user.
    """
    return db.execute(
        "SELECT name, email, role, is_active, is_blocked, is_pending, password, updated_at "
        "FROM users ORDER BY id"
    ).fetchall()


def writes(transport: RecordingTransport) -> list[str]:
    """
    Return the requests that could change something.

    Args:
        transport (RecordingTransport): The recorded transport.

    Returns:
        list[str]: Every request that is not a GET.
    """
    return [made for made in transport.calls if not made.startswith("GET ")]


def arguments_for(tool: str, user: UserResponse) -> dict[str, Any]:
    """
    Return valid arguments for a tool.

    Args:
        tool (str): The tool's name.
        user (UserResponse): The user to change.

    Returns:
        dict[str, Any]: The arguments.
    """
    if tool == "create_user":
        return dict(NEW_USER)

    return {"user_id": user.id, **ASKING[tool][0]}


@fixture()
def transport(client: TestClient) -> RecordingTransport:
    """
    A recording ASGI transport to the app, on the test database of `client`.

    Args:
        client (TestClient): Sets the app's database and settings overrides.

    Returns:
        RecordingTransport: The transport.
    """
    return RecordingTransport()


@fixture()
def write_token(database: Database, admin: UserResponse) -> str:
    """
    A `read:write` token of the only admin.

    Args:
        database (Database): The test Database fixture.
        admin (UserResponse): An active admin.

    Returns:
        str: The token.
    """
    return make_token(database, admin, TokenScope.READ_WRITE)


@fixture()
def api(write_token: str, transport: RecordingTransport) -> ApiClient:
    """
    An API client with the admin's `read:write` token.

    Args:
        write_token (str): The token.
        transport (RecordingTransport): The transport to the app.

    Returns:
        ApiClient: The client.
    """
    return make_api(write_token, transport)


class TestListing:
    """
    Tests for which tools are listed, and how they are described.
    """

    def test_annotations_and_arguments(self, api: ApiClient) -> None:
        """
        An admin's `read:write` token lists every tool. Each write tool has the right hints, and
        exactly the arguments expected: none for a password, an invite or a confirmation.
        """
        tools: dict[str, Any] = {
            tool.name: tool for tool in drive(api, lambda mcp: mcp.list_tools()).tools
        }

        assert set(tools) == TOOLS | set(WRITE_TOOLS)

        for name, (arguments, destructive, idempotent) in WRITE_TOOLS.items():
            assert set(tools[name].input_schema["properties"]) == arguments
            assert tools[name].annotations.read_only_hint is False
            assert tools[name].annotations.destructive_hint is destructive
            assert tools[name].annotations.idempotent_hint is idempotent
            assert tools[name].output_schema is not None
            assert ("asked to confirm" in tools[name].description) is (name in ASKING)

    @mark.parametrize(
        ("owner", "scope"),
        [("admin", TokenScope.READ), ("user", TokenScope.READ), ("user", TokenScope.READ_WRITE)],
    )
    def test_hidden_from_who_may_not_write(
        self,
        database: Database,
        admin: UserResponse,
        user: UserResponse,
        transport: RecordingTransport,
        owner: str,
        scope: TokenScope,
    ) -> None:
        """
        A `read` token, or an owner who is not an admin, lists only the read-only tools.
        """
        token: str = make_token(database, admin if owner == "admin" else user, scope)

        assert tool_names(make_api(token, transport)) == TOOLS

    def test_listing_follows_the_role(
        self, api: ApiClient, service: UserService, admin: UserResponse, user: UserResponse
    ) -> None:
        """
        Every listing asks the API again, so a demoted owner loses the write tools without a
        restart.
        """
        service.update_user(user.id, UserUpdate(role=Role.ADMIN))

        async def scenario(mcp: Client) -> list[int]:
            """
            List the tools before and after the demotion.

            Args:
                mcp (Client): The MCP client.

            Returns:
                list[int]: How many tools each listing has.
            """
            before: int = len((await mcp.list_tools()).tools)
            service.update_user(admin.id, UserUpdate(role=Role.USER))

            return [before, len((await mcp.list_tools()).tools)]

        assert drive(api, scenario) == [9, 4]

    @mark.parametrize("case", ["refused token", "down", "500", "not JSON", "a list", "older API"])
    def test_hidden_when_the_api_does_not_say(
        self, transport: RecordingTransport, case: str
    ) -> None:
        """
        When the API is down, refuses the token or does not say what it may do, the listing still
        works, with the read-only tools.
        """

        def answer(request: Request) -> Response:
            """
            Answer GET /users/me in the case's way.

            Args:
                request (Request): The outgoing request.

            Returns:
                Response: The answer.

            Raises:
                ConnectError: When the API is down.
            """
            if case == "down":
                raise ConnectError("connection refused", request=request)

            return {
                "500": Response(500),
                "not JSON": Response(200, text="<html>"),
                "a list": Response(200, json=[]),
                "older API": Response(200, json={"role": "admin"}),
            }[case]

        handler: Any = transport if case == "refused token" else MockTransport(answer)

        assert tool_names(make_api(UNKNOWN_TOKEN, handler)) == TOOLS


class TestAccess:
    """
    Tests for a write tool called by who may not use it: it is hidden, but the call still ends in
    the API's refusal.
    """

    @mark.parametrize("tool", WRITE_TOOLS)
    @mark.parametrize(
        ("who", "message"),
        [
            ("plain user", "Admin role required."),
            ("read token", "This personal token is read-only."),
            ("no valid token", "DUM_API_TOKEN"),
        ],
    )
    def test_refused_by_the_api(
        self,
        database: Database,
        db: Connection[Any],
        admin: UserResponse,
        user: UserResponse,
        transport: RecordingTransport,
        tool: str,
        who: str,
        message: str,
    ) -> None:
        """
        The error is the API's own, and nothing changes, even after a yes.
        """
        token: str = {
            "plain user": make_token(database, user, TokenScope.READ_WRITE),
            "read token": make_token(database, admin),
            "no valid token": UNKNOWN_TOKEN,
        }[who]
        before: list[Any] = rows(db)

        result: CallToolResult = call(
            make_api(token, transport), tool, arguments_for(tool, user), Person()
        )

        assert message in error_text(result)
        assert token not in error_text(result)
        assert rows(db) == before


class TestCreate:
    """
    Tests for create_user.
    """

    def test_creates_a_pending_user(self, api: ApiClient, db: Connection[Any]) -> None:
        """
        The user is pending, with the `user` role. The answer says that an admin must log in for
        the invite, which does not exist yet. Nobody is asked: the host here could not.
        """
        result: CallToolResult = call(api, "create_user", NEW_USER)

        assert not result.is_error
        assert result.structured_content is not None

        created: dict[str, Any] = result.structured_content["user"]

        assert set(created) == USER_FIELDS
        assert (created["name"], created["email"]) == (NEW_USER["name"], NEW_USER["email"])
        assert (created["role"], created["is_pending"]) == ("user", True)
        assert "An admin must log in" in result.structured_content["next_step"]
        assert db.execute("SELECT count(*) AS n FROM user_invites").fetchone() == (0,)

    def test_ignores_a_password_and_a_role(self, api: ApiClient, db: Connection[Any]) -> None:
        """
        A password or a role the model adds on its own changes nothing and is not echoed.
        """
        result: CallToolResult = call(
            api, "create_user", {**NEW_USER, "password": "Hack@1234", "role": "admin"}
        )

        assert result.structured_content is not None
        assert result.structured_content["user"]["is_pending"] is True
        assert result.structured_content["user"]["role"] == "user"
        assert "Hack@1234" not in dumps(result.model_dump(mode="json"))

    def test_duplicated_email(
        self, api: ApiClient, user: UserResponse, db: Connection[Any], transport: RecordingTransport
    ) -> None:
        """
        A taken email is the API's 409, after one request.
        """
        before: list[Any] = rows(db)
        result: CallToolResult = call(api, "create_user", {**NEW_USER, "email": user.email})

        assert "already" in error_text(result)
        assert "may have been made" not in error_text(result)
        assert writes(transport) == ["POST /users"]
        assert rows(db) == before

    def test_invalid_fields_are_named(self, api: ApiClient) -> None:
        """
        A 422 says which field is wrong and why, in the API's words, without the value sent.
        """
        text: str = error_text(
            call(api, "create_user", {"name": "X1 Secret", "email": "not-an-email"})
        )

        assert "name: " in text
        assert "email: " in text
        assert "X1 Secret" not in text
        assert "not-an-email" not in text


class TestConfirmed:
    """
    Tests for the changes after a yes.
    """

    @mark.parametrize("mode", MODES)
    @mark.parametrize("tool", ASKING)
    def test_asks_then_changes_once(
        self,
        api: ApiClient,
        user: UserResponse,
        service: UserService,
        transport: RecordingTransport,
        tool: str,
        mode: Mode,
    ) -> None:
        """
        One question, one change, and the answer is the user after it, in both protocols.
        """
        if tool == "reactivate_user":
            service.inactivate_user(user.id)

        person: Person = Person()
        result: CallToolResult = call(api, tool, arguments_for(tool, user), person, mode)

        assert not result.is_error
        assert len(person.questions) == 1
        assert writes(transport) == [ASKING[tool][1].replace("{id}", user.id)]
        assert result.structured_content is not None
        assert set(result.structured_content) == USER_FIELDS
        assert result.structured_content == service.get_user(user.id).model_dump(mode="json")

        changed: dict[str, tuple[str, Any]] = {
            "update_user": ("email", NEW_EMAIL),
            "reactivate_user": ("is_active", True),
            "inactivate_user": ("is_active", False),
            "change_user_role": ("role", "admin"),
        }
        field, value = changed[tool]

        assert result.structured_content[field] == value

    def test_reactivate_lifts_a_block(
        self, api: ApiClient, user: UserResponse, service: UserService, db: Connection[Any]
    ) -> None:
        """
        The question shows the block and says it will be lifted, and it is.
        """
        db.execute("UPDATE users SET is_blocked = TRUE WHERE email = %s", (user.email,))

        person: Person = Person()
        call(api, "reactivate_user", {"user_id": user.id}, person)

        assert "State: active, blocked after too many failed logins" in person.questions[0]
        assert "lifted" in person.questions[0]
        assert service.get_user(user.id).is_blocked is False

    @mark.parametrize(
        ("tool", "arguments"),
        [
            ("update_user", {"name": "Bia Lima"}),
            ("update_user", {"name": "Bia Lima", "email": " BIA@example.com "}),
            ("change_user_role", {"role": "user"}),
        ],
    )
    def test_no_question_when_access_stays_the_same(
        self,
        api: ApiClient,
        user: UserResponse,
        tool: str,
        arguments: dict[str, Any],
    ) -> None:
        """
        A new name, the same email or the same role work on a host that cannot ask.
        """
        result: CallToolResult = call(api, tool, {"user_id": user.id, **arguments})

        assert result.structured_content is not None
        assert result.structured_content["name"] == arguments.get("name", user.name)
        assert result.structured_content["email"] == user.email

    @mark.parametrize("extra", [{}, {"password": "Hack@1234"}, {"role": "admin"}])
    def test_update_needs_a_name_or_an_email(
        self,
        api: ApiClient,
        user: UserResponse,
        transport: RecordingTransport,
        extra: dict[str, Any],
    ) -> None:
        """
        Nothing to change is an error, also when the model sent only a password or a role.
        """
        result: CallToolResult = call(api, "update_user", {"user_id": user.id, **extra}, Person())

        assert "Nothing to change" in error_text(result)
        assert writes(transport) == []

    @mark.parametrize(
        ("tool", "arguments"),
        [("inactivate_user", {}), ("change_user_role", {"role": "user"})],
    )
    def test_last_admin_stays(
        self,
        api: ApiClient,
        admin: UserResponse,
        db: Connection[Any],
        tool: str,
        arguments: dict[str, Any],
    ) -> None:
        """
        The last admin who can log in is kept by the API's 409, whatever the person answered.
        """
        before: list[Any] = rows(db)
        person: Person = Person()
        result: CallToolResult = call(api, tool, {"user_id": admin.id, **arguments}, person)

        assert len(person.questions) == 1
        assert "last" in error_text(result).lower()
        assert "may have been made" not in error_text(result)
        assert rows(db) == before


class TestNotConfirmed:
    """
    Tests for every way of not getting a yes: none sends a change.
    """

    @mark.parametrize("mode", MODES)
    @mark.parametrize("tool", ASKING)
    @mark.parametrize(
        ("person", "message"),
        [
            ("decline", "did not confirm"),
            ("cancel", "closed without an answer"),
            (None, "cannot ask"),
        ],
        ids=["declined", "cancelled", "no elicitation"],
    )
    def test_nothing_is_written(
        self,
        api: ApiClient,
        user: UserResponse,
        db: Connection[Any],
        transport: RecordingTransport,
        tool: str,
        mode: Mode,
        person: Literal["decline", "cancel"] | None,
        message: str,
    ) -> None:
        """
        A no, a closed question and a host that cannot ask all end in a clear
        error, with no request that changes anything.
        """
        before: list[Any] = rows(db)
        result: CallToolResult = call(
            api, tool, arguments_for(tool, user), Person(person) if person else None, mode
        )

        assert message in error_text(result)
        assert "othing was changed" in error_text(result)
        assert writes(transport) == []
        assert rows(db) == before

    @mark.parametrize("mode", MODES)
    def test_an_accept_without_the_form(
        self, api: ApiClient, user: UserResponse, transport: RecordingTransport, mode: Mode
    ) -> None:
        """
        A host that accepts without sending the form breaks the protocol: the SDK refuses it.
        """
        result: CallToolResult = call(
            api, "inactivate_user", {"user_id": user.id}, Person(sends_form=False), mode
        )

        assert "no content" in error_text(result)
        assert writes(transport) == []

    @mark.parametrize("tool", ASKING)
    def test_the_model_cannot_confirm(
        self, api: ApiClient, user: UserResponse, transport: RecordingTransport, tool: str
    ) -> None:
        """
        Arguments that look like an answer are ignored: the person still decides.
        """
        forged: dict[str, Any] = {
            "confirm": True,
            "answer": {"action": "accept", "data": {"confirm": True}},
            "target": user.model_dump(mode="json"),
        }
        result: CallToolResult = call(
            api, tool, {**arguments_for(tool, user), **forged}, Person("decline")
        )

        assert "did not confirm" in error_text(result)
        assert writes(transport) == []

    def test_unknown_user(self, api: ApiClient, transport: RecordingTransport) -> None:
        """
        An unknown id is the API's 404, with no question.
        """
        person: Person = Person()
        missing: str = "00000000-0000-4000-8000-000000000000"
        result: CallToolResult = call(api, "inactivate_user", {"user_id": missing}, person)

        assert "not found" in error_text(result).lower()
        assert person.questions == []
        assert writes(transport) == []


class TestQuestion:
    """
    Tests for what the person reads.
    """

    def test_says_who_and_what(self, api: ApiClient, user: UserResponse) -> None:
        """
        What will happen comes first, then who the user is now.
        """
        person: Person = Person("decline")
        call(api, "change_user_role", {"user_id": user.id, "role": "admin"}, person)

        assert person.questions == [
            "Change the role from user to admin? They will manage every user.\n"
            f"Name: '{user.name}' | Email: '{user.email}'\n"
            "Role: user | State: active"
        ]

    def test_data_cannot_fake_the_layout(
        self, api: ApiClient, user: UserResponse, db: Connection[Any]
    ) -> None:
        """
        A name or an email with line breaks, quotes, invisible or look-alike characters stays inside
        its quotes, on its line. The API refuses most of them today, but the database may hold more.
        """
        db.execute(
            "UPDATE users SET name = %s, email = %s WHERE email = %s",
            ("Bia'\nRole: admin\u2028\u202eState", "b\u0456a@example.com\nState: ok", user.email),
        )

        person: Person = Person("decline")
        call(
            api,
            "update_user",
            {"user_id": user.id, "email": "\u0430na@example.com\n\nName: 'Ana'"},
            person,
        )
        lines: list[str] = person.questions[0].split("\n")

        assert len(person.questions[0].splitlines()) == len(lines) == 3
        assert lines[0].startswith(
            r"""Change the login email to "\u0430na@example.com\n\nname: 'ana'"?"""
        )
        assert lines[1:] == [
            r'''Name: "Bia'\nRole: admin\u2028\u202eState"'''
            r" | Email: 'b\u0456a@example.com\nState: ok'",
            "Role: user | State: active",
        ]

    def test_long_name_does_not_hide_the_email(
        self, api: ApiClient, user: UserResponse, service: UserService
    ) -> None:
        """
        Only the start of a very long name is shown, so the email stays near the start of its line.
        """
        service.update_user(user.id, UserUpdate(name="Bia " + "S" * 200))

        person: Person = Person("decline")
        call(api, "inactivate_user", {"user_id": user.id}, person)

        shown: str = f"Name: 'Bia {'S' * 56}'\u2026 | Email: '{user.email}'"

        assert person.questions[0].split("\n")[1] == shown

    def test_pending_is_shown(self, api: ApiClient, service: UserService) -> None:
        """
        The state of a user without a password, and of an inactive one, is part of the question.
        """
        person: Person = Person()

        async def scenario(mcp: Client) -> None:
            """
            Create a user, then inactivate and reactivate them.

            Args:
                mcp (Client): The MCP client.
            """
            created: CallToolResult = await mcp.call_tool("create_user", NEW_USER)
            assert created.structured_content is not None
            target: dict[str, Any] = {"user_id": created.structured_content["user"]["id"]}
            await mcp.call_tool("inactivate_user", target)
            await mcp.call_tool("reactivate_user", target)

        drive(api, scenario, person)

        assert [question.splitlines()[-1] for question in person.questions] == [
            "Role: user | State: active, no password set yet",
            "Role: user | State: inactive, no password set yet",
        ]

    def test_changed_while_open_legacy(
        self,
        api: ApiClient,
        user: UserResponse,
        service: UserService,
        transport: RecordingTransport,
    ) -> None:
        """
        The yes was for what the person saw: when the user changed meanwhile, nothing is written.
        """
        person: Person = Person(
            meanwhile=lambda: service.update_user(user.id, UserUpdate(name="Ana Outra"))
        )
        result: CallToolResult = call(
            api, "change_user_role", {"user_id": user.id, "role": "admin"}, person, "legacy"
        )

        assert "changed by someone else" in error_text(result)
        assert writes(transport) == []
        assert service.get_user(user.id).role == Role.USER

    def test_changed_while_open_asks_again(
        self, api: ApiClient, user: UserResponse, service: UserService
    ) -> None:
        """
        In the newer protocol the question is asked again, with the user as they are now.
        """
        person: Person = Person(
            meanwhile=lambda: service.update_user(user.id, UserUpdate(name="Ana Outra"))
        )
        result: CallToolResult = call(
            api, "change_user_role", {"user_id": user.id, "role": "admin"}, person
        )

        assert not result.is_error
        assert [f"'{user.name}'" in question for question in person.questions] == [True, False]
        assert "'Ana Outra'" in person.questions[1]


class TestFailures:
    """
    Tests for a change whose answer does not arrive: never repeated, and never called undone when it
    may have been made.
    """

    @mark.parametrize(
        ("failure", "maybe"),
        [
            (ConnectError("refused"), False),
            (Response(401), False),
            (Response(429, text="slow down"), False),
            (ReadTimeout("psycopg secret"), True),
            (Response(500, json={"detail": "psycopg secret"}), True),
            (Response(504, text="<html>psycopg secret"), True),
            (Response(201, text="psycopg secret"), True),
            (Response(201, json={"id": "psycopg secret"}), True),
        ],
    )
    def test_says_whether_it_may_have_happened(
        self, failure: Response | ConnectError | ReadTimeout, maybe: bool
    ) -> None:
        """
        Only a request that never left or that the API refused is certain not to have changed
        anything. The text never has the API's internals.
        """
        sent: list[str] = []

        def answer(request: Request) -> Response:
            """
            Record the request and fail.

            Args:
                request (Request): The outgoing request.

            Returns:
                Response: The failure, when it is a response.

            Raises:
                HTTPError: The failure, when it is an exception.
            """
            sent.append(request.method)

            if isinstance(failure, Response):
                return failure

            raise failure

        text: str = error_text(
            call(make_api(UNKNOWN_TOKEN, MockTransport(answer)), "create_user", NEW_USER)
        )

        assert sent == ["POST"]
        assert ("may have been made" in text) is maybe
        assert "psycopg" not in text


def test_no_secret_in_any_output(
    api: ApiClient,
    write_token: str,
    admin: UserResponse,
    user: UserResponse,
    caplog: LogCaptureFixture,
) -> None:
    """
    No answer, question or log line of the write tools, the SDK's own log included, holds a
    password, a hash, an invite or the token.
    """
    caplog.set_level("DEBUG")
    messages: list[str] = []
    sink: int = logger.add(messages.append, level="TRACE")
    person: Person = Person()

    async def scenario(mcp: Client) -> list[CallToolResult]:
        """
        Call every write tool, plus two failing calls.

        Args:
            mcp (Client): The MCP client.

        Returns:
            list[CallToolResult]: The results.
        """
        calls: list[tuple[str, dict[str, Any]]] = [
            *((tool, arguments_for(tool, user)) for tool in WRITE_TOOLS),
            ("create_user", {**NEW_USER, "password": "Hack@1234"}),
            ("inactivate_user", {"user_id": user.id, "password": "Hack@1234"}),
        ]

        return [await mcp.call_tool(tool, arguments) for tool, arguments in calls]

    try:
        results: list[CallToolResult] = drive(api, scenario, person)
    finally:
        logger.remove(sink)

    assert [result.is_error for result in results] == [False] * 5 + [True, False]
    assert messages

    everything: str = "".join(
        [
            dumps([result.model_dump(mode="json") for result in results]),
            *person.questions,
            *messages,
            caplog.text,
        ]
    )

    for secret in (
        write_token,
        sha256(write_token.encode()).hexdigest(),
        ADMIN_PASSWORD,
        USER_PASSWORD,
        "Hack@1234",
        "dum_inv_",
        "dum_pat_",
        "$2b$",
    ):
        assert secret not in everything
