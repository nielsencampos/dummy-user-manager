"""
MCP HTTP Service Tests

The MCP server as a service, for several callers at once. The SDK's client talks to the service
through an ASGI transport, so no network is used, and behind the service there is either the real
API, on the test database, or a fake one that holds requests of different callers until they
overlap. What matters most here is that nothing of one caller reaches another.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from itertools import cycle
from json import dumps, loads
from os import environ
from signal import SIGTERM
from socket import create_connection, socket
from subprocess import PIPE, Popen
from subprocess import run as run_process
from sys import executable
from threading import Event as ThreadEvent
from threading import Thread
from time import monotonic, sleep, time
from typing import Any, Final, Literal

from anyio import Event, create_task_group, move_on_after, run
from anyio import sleep as sleep_async
from httpx2 import (
    ASGITransport,
    AsyncBaseTransport,
    AsyncClient,
    ConnectError,
    MockTransport,
    Request,
    Response,
    TransportError,
)
from httpx2 import get as http_get
from httpx2 import post as http_post
from jwt import encode
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult
from pytest import LogCaptureFixture, MonkeyPatch, fixture, mark, raises
from starlette.applications import Starlette

from dummy_user_manager.core import ConfigurationError
from dummy_user_manager.db import Connection, Database
from dummy_user_manager.mcp_server import (
    CallerApiClient,
    ServiceSettings,
    build_http_app,
    build_server,
    check_api_url,
    http_service,
    load_service_settings,
)
from dummy_user_manager.schemas import TokenScope, UserResponse, UserUpdate
from dummy_user_manager.services import UserService

from .conftest import RecordingTransport
from .test_mcp_server import (
    API_URL,
    TOOLS,
    UNKNOWN_TOKEN,
    error_text,
    make_api,
    make_token,
)
from .test_mcp_write_tools import MODES, WRITE_TOOLS, Mode, Person

SERVICE_URL: Final[str] = "http://127.0.0.1:8001"
STATE_KEY: Final[str] = "a-state-key-that-only-tests-use-0123456789"
SETTINGS: Final[ServiceSettings] = ServiceSettings(
    api_url=API_URL,
    state_key=STATE_KEY,
    host="127.0.0.1",
    port=8001,
    allowed_hosts=("mcp.example.com",),
)
TARGET_ID: Final[str] = "00000000-0000-4000-8000-00000000000a"
OTHER_ID: Final[str] = "00000000-0000-4000-8000-00000000000b"
REFUSED_STATE: Final[str] = "Invalid or expired requestState"
# The smallest request the older protocol takes without a handshake.
PING: Final[dict[str, Any]] = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
ACCEPT: Final[dict[str, str]] = {"Accept": "application/json, text/event-stream"}


def token_of(letter: str) -> str:
    """
    Build a token with the right format.

    Args:
        letter (str): What tells it apart.

    Returns:
        str: The token.
    """
    return "dum_pat_" + letter * 43


class FakeApi(AsyncBaseTransport):
    """
    An API where every answer carries the name of the caller, by their token. A request waits for
    one of another caller, so that the two overlap inside the service.
    """

    def __init__(self, callers: dict[str, tuple[str, str, str]]) -> None:
        """
        Initialize the API.

        Args:
            callers (dict[str, tuple[str, str, str]]): The name, role and scope of each token.
        """
        self.callers: dict[str, tuple[str, str, str]] = callers
        self.calls: list[tuple[str, str]] = []
        self.cookies: list[str] = []
        self.overlaps: int = 0
        self._waiting: tuple[str, Event] | None = None

    async def _meet(self, token: str) -> None:
        """
        Wait a moment for another caller's request.

        Args:
            token (str): This caller's token.
        """
        if self._waiting is not None and self._waiting[0] != token:
            self._waiting[1].set()
            self._waiting = None
            self.overlaps += 1
            return

        mine: Event = Event()
        self._waiting = (token, mine)

        with move_on_after(0.05):
            await mine.wait()

    async def handle_async_request(self, request: Request) -> Response:
        """
        Answer as the API would to this token, with a user whose name is the caller's.

        Args:
            request (Request): The service's request.

        Returns:
            Response: The answer.
        """
        token: str = request.headers["authorization"].removeprefix("Bearer ")
        name, role, scope = self.callers[token]
        path: str = request.url.path

        self.calls.append((name, f"{request.method} {path}"))
        self.cookies.append(request.headers.get("cookie", ""))
        await self._meet(token)

        user: dict[str, Any] = {
            "id": TARGET_ID if path == "/users/me" else path.split("/")[2],
            "name": f"{name} Silva",
            "email": f"{name.lower()}@example.com",
            "role": role if path == "/users/me" else "user",
            "is_active": True,
            "is_blocked": False,
            "is_pending": False,
            "created_at": "2026-01-01T00:00:00Z",
            "updated_at": "2026-01-01T00:00:00Z",
        }

        if path == "/users/me":
            return Response(
                200, json=user | {"token_scope": scope}, headers={"Set-Cookie": f"who={name}"}
            )

        if role != "admin" or (request.method != "GET" and scope != "read:write"):
            return Response(403, json={"detail": f"{name} may not."})

        return Response(200, json=user)


@asynccontextmanager
async def serving(*transports: AsyncBaseTransport) -> AsyncIterator[AsyncBaseTransport]:
    """
    Run a replica of the service for each API transport, all with the same state key, behind a
    balancer that never sends two requests in a row to the same one.

    Args:
        *transports (AsyncBaseTransport): How each replica reaches the API.

    Yields:
        AsyncBaseTransport: The way to the balancer.
    """
    async with replicas(*((SETTINGS, transport) for transport in transports)) as balancer:
        yield balancer


@asynccontextmanager
async def replicas(
    *parts: tuple[ServiceSettings, AsyncBaseTransport],
) -> AsyncIterator[AsyncBaseTransport]:
    """
    Run one replica for each pair of settings and API transport, behind a balancer.

    Args:
        *parts (tuple[ServiceSettings, AsyncBaseTransport]): The replicas.

    Yields:
        AsyncBaseTransport: The way to the balancer.
    """
    apis: list[CallerApiClient] = [CallerApiClient(API_URL, transport) for _, transport in parts]
    apps: list[Starlette] = [
        build_http_app(settings, api) for (settings, _), api in zip(parts, apis, strict=True)
    ]
    turns: Iterator[ASGITransport] = cycle([ASGITransport(app=app) for app in apps])

    class Balancer(AsyncBaseTransport):
        """
        Hands each request to the next replica.
        """

        async def handle_async_request(self, request: Request) -> Response:
            """
            Pass the request on.

            Args:
                request (Request): The client's request.

            Returns:
                Response: The replica's answer.
            """
            return await next(turns).handle_async_request(request)

    async with create_task_group() as tasks:
        stop: Event = Event()

        async def live(app: Starlette, up: Event) -> None:
            """
            Keep one replica running, its lifespan in a task of its own.

            Args:
                app (Starlette): The replica.
                up (Event): Set when it is ready.
            """
            async with app.router.lifespan_context(app):
                up.set()
                await stop.wait()

        for app in apps:
            up: Event = Event()
            tasks.start_soon(live, app, up)
            await up.wait()

        try:
            yield Balancer()
        finally:
            stop.set()

    for api in apis:
        await api.aclose()


@asynccontextmanager
async def connected(
    transport: AsyncBaseTransport, token: str, person: Any = None, mode: Mode = "auto"
) -> AsyncIterator[Client]:
    """
    Connect an MCP client to the service.

    Args:
        transport (AsyncBaseTransport): The way to the service.
        token (str): The caller's personal token.
        person (Any): Who answers the confirmation; None is a host that cannot ask.
        mode (Mode): The protocol: the newest, or the one before it.

    Yields:
        Client: The client.
    """
    async with AsyncClient(
        transport=transport, headers={"Authorization": f"Bearer {token}"}
    ) as http:
        streams: Any = streamable_http_client(f"{SERVICE_URL}/mcp", http_client=http)

        async with Client(streams, mode=mode, elicitation_callback=person) as mcp:
            yield mcp


def drive(
    api: AsyncBaseTransport,
    token: str,
    scenario: Callable[[Client], Awaitable[Any]],
    person: Any = None,
    mode: Mode = "auto",
) -> Any:
    """
    Run a scenario of one caller against two replicas.

    Args:
        api (AsyncBaseTransport): How the replicas reach the API.
        token (str): The caller's personal token.
        scenario (Callable[[Client], Awaitable[Any]]): What to do with the MCP client.
        person (Any): Who answers the confirmation.
        mode (Mode): The protocol.

    Returns:
        Any: What the scenario returns.
    """

    async def main() -> Any:
        """
        Run the scenario.

        Returns:
            Any: What the scenario returns.
        """
        async with serving(api, api) as service, connected(service, token, person, mode) as mcp:
            return await scenario(mcp)

    return run(main)


def request(
    method: str = "POST",
    path: str = "/mcp",
    headers: dict[str, str] | None = None,
    api: AsyncBaseTransport | None = None,
    content: bytes | None = None,
) -> Response:
    """
    Send one plain HTTP request to the service.

    Args:
        method (str): The HTTP method.
        path (str): The path.
        headers (dict[str, str] | None): Headers on top of a valid request's.
        api (AsyncBaseTransport | None): The API; by default, one that must not be reached.
        content (bytes | None): The body; a ping by default.

    Returns:
        Response: The answer.
    """

    def unreachable(_: Request) -> Response:
        """
        Fail the test: the request should have been refused before the API.

        Args:
            _ (Request): The request.

        Raises:
            AssertionError: Always.
        """
        raise AssertionError("the API was reached")

    async def main() -> Response:
        """
        Send the request.

        Returns:
            Response: The answer.
        """
        async with (
            serving(api or MockTransport(unreachable)) as service,
            AsyncClient(transport=service, base_url=SERVICE_URL) as http,
        ):
            return await http.request(
                method,
                path,
                content=dumps(PING) if content is None else content,
                headers={"Content-Type": "application/json", **ACCEPT, **(headers or {})},
            )

    return run(main)


def bearer(token: str = UNKNOWN_TOKEN) -> dict[str, str]:
    """
    Build the authorization header.

    Args:
        token (str): The token.

    Returns:
        dict[str, str]: The header.
    """
    return {"Authorization": f"Bearer {token}"}


# ─── One caller never reaches another ────────────────────────────────────────


@mark.parametrize("count", [1, 2])
def test_callers_at_the_same_time_never_mix(count: int) -> None:
    """
    Two admins with `read:write` and a user with `read`, all at once and interleaved inside the
    service, on one replica and on two: each gets their own list of tools, their own data and
    their own questions, and the API gets each request with its own caller's token.
    """
    api: FakeApi = FakeApi(
        {
            token_of("a"): ("Ana", "admin", "read:write"),
            token_of("b"): ("Bia", "admin", "read:write"),
            token_of("c"): ("Caio", "user", "read"),
        }
    )
    rounds: int = 6

    async def caller(service: AsyncBaseTransport, token: str) -> None:
        """
        List, read, change and confirm, again and again, checking whose answers come back.

        Args:
            service (AsyncBaseTransport): The way to the service.
            token (str): The caller's token.
        """
        name, role, _ = api.callers[token]
        person: Person = Person()
        mine: str = f"{name} Silva"

        async with connected(service, token, person) as mcp:
            for _ in range(rounds):
                tools: set[str] = {tool.name for tool in (await mcp.list_tools()).tools}
                who: CallToolResult = await mcp.call_tool("whoami")
                changed: CallToolResult = await mcp.call_tool(
                    "inactivate_user", {"user_id": TARGET_ID}
                )

                assert tools == (TOOLS | set(WRITE_TOOLS) if role == "admin" else TOOLS)
                assert who.structured_content is not None
                assert who.structured_content["name"] == mine

                if role == "admin":
                    assert changed.structured_content is not None
                    assert changed.structured_content["name"] == mine
                else:
                    assert error_text(changed).endswith("Caio may not.")

        assert len(person.questions) == (rounds if role == "admin" else 0)
        assert all(repr(mine) in question for question in person.questions)

    async def main() -> None:
        """
        Run the three callers at once.
        """
        async with serving(*[api] * count) as service, create_task_group() as tasks:
            for token in api.callers:
                tasks.start_soon(caller, service, token)

    run(main)

    patches: list[str] = [name for name, call in api.calls if call.startswith("PATCH")]

    assert sorted(patches) == ["Ana"] * rounds + ["Bia"] * rounds
    assert api.overlaps > rounds  # they did run interleaved
    assert set(api.cookies) == {""}  # nor does what the API's front sets for one go with another


@mark.parametrize("mode", MODES)
def test_older_protocol_keeps_callers_apart_too(mode: Mode) -> None:
    """
    In both protocols, what runs outside the request's own task still has its caller's token.
    """
    api: FakeApi = FakeApi(
        {
            token_of("a"): ("Ana", "admin", "read:write"),
            token_of("c"): ("Caio", "user", "read"),
        }
    )
    seen: dict[str, list[tuple[str, int]]] = {}

    async def caller(service: AsyncBaseTransport, token: str) -> None:
        """
        Ask who they are and what they may use, again and again.

        Args:
            service (AsyncBaseTransport): The way to the service.
            token (str): The caller's token.
        """
        async with connected(service, token, None, mode) as mcp:
            for _ in range(5):
                who: CallToolResult = await mcp.call_tool("whoami")
                tools: int = len((await mcp.list_tools()).tools)

                assert who.structured_content is not None
                seen.setdefault(token, []).append((who.structured_content["name"], tools))

    async def main() -> None:
        """
        Run both callers at once.
        """
        async with serving(api, api) as service, create_task_group() as tasks:
            for token in api.callers:
                tasks.start_soon(caller, service, token)

    run(main)

    assert seen == {
        token_of("a"): [("Ana Silva", len(TOOLS | set(WRITE_TOOLS)))] * 5,
        token_of("c"): [("Caio Silva", len(TOOLS))] * 5,
    }
    assert api.overlaps > 0


def test_no_request_no_token() -> None:
    """
    Outside a request the client sends nothing: it never falls back to a token it saw before.
    """

    async def main() -> str:
        """
        Use the client directly.

        Returns:
            str: The error.
        """
        api: CallerApiClient = CallerApiClient(API_URL, MockTransport(lambda _: Response(200)))

        with raises(Exception, match="refused your personal token") as error:
            await api.get("/users/me")

        await api.aclose()

        return str(error.value)

    assert "DUM_API_TOKEN" not in run(main)


# ─── An answer counts only for what was asked ────────────────────────────────


def answered_call() -> tuple[FakeApi, dict[str, Any], dict[str, str]]:
    """
    Confirm an inactivation as Ana, and keep the request that carried her yes.

    Returns:
        tuple[FakeApi, dict[str, Any], dict[str, str]]: The API, with nothing recorded, and that
            request's body and headers.
    """
    api: FakeApi = FakeApi(
        {
            token_of("a"): ("Ana", "admin", "read:write"),
            token_of("b"): ("Bia", "admin", "read:write"),
        }
    )
    sent: list[Request] = []

    async def main() -> None:
        """
        Make the call, recording what the client sends.
        """
        async with serving(api) as service:

            async def record(request: Request) -> Response:
                """
                Record the request and pass it on.

                Args:
                    request (Request): The client's request.

                Returns:
                    Response: The answer.
                """
                sent.append(request)
                return await service.handle_async_request(request)

            async with connected(MockTransport(record), token_of("a"), Person()) as mcp:
                await mcp.call_tool("inactivate_user", {"user_id": TARGET_ID})

    run(main)

    last: Request = next(one for one in sent if b'"requestState"' in one.content)
    body: dict[str, Any] = loads(last.content)

    api.calls.clear()

    return api, body, {k: v for k, v in last.headers.items() if k != "content-length"}


@mark.parametrize(
    "case", ["same", "other caller", "other user", "other tool", "other key", "expired", "no state"]
)
def test_an_answer_counts_only_for_its_question(
    case: str, monkeypatch: MonkeyPatch, caplog: LogCaptureFixture
) -> None:
    """
    A yes works only for the caller, the tool and the arguments it was asked for, for a while, on
    a service with the same key. Without the sealed question, a yes is no answer: it asks again.
    """
    api, body, headers = answered_call()
    settings: ServiceSettings = SETTINGS
    params: dict[str, Any] = body["params"]

    if case == "other caller":
        headers["authorization"] = f"Bearer {token_of('b')}"
    elif case == "other user":
        params["arguments"]["user_id"] = OTHER_ID
    elif case == "other tool":
        params["name"] = headers["mcp-name"] = "reactivate_user"
    elif case == "other key":
        settings = ServiceSettings(API_URL, STATE_KEY[::-1], "127.0.0.1", 8001, ())
    elif case == "expired":
        monkeypatch.setattr("mcp.server.request_state.time.time", lambda: time() + 601)
    elif case == "no state":
        del params["requestState"]

    async def main() -> Response:
        """
        Send the recorded request again.

        Returns:
            Response: The answer.
        """
        async with replicas((settings, api)) as service, AsyncClient(transport=service) as http:
            return await http.post(f"{SERVICE_URL}/mcp", content=dumps(body), headers=headers)

    answer: dict[str, Any] = run(main).json()
    writes: list[str] = [call for _, call in api.calls if not call.startswith("GET")]

    if case == "same":
        assert writes == [f"PATCH /users/{TARGET_ID}/inactivate"]
    elif case == "no state":
        assert writes == []
        assert answer["result"]["resultType"] == "input_required"
    else:
        assert writes == []
        assert answer["error"]["message"] == REFUSED_STATE
        assert token_of("a") not in caplog.text


@mark.parametrize("change", ["nothing", "the change itself", "email", "put back"])
def test_the_same_yes_sent_again(
    admin: UserResponse,
    user: UserResponse,
    database: Database,
    service: UserService,
    transport: RecordingTransport,
    change: str,
) -> None:
    """
    On the real API, a yes that comes again for the very same call counts only while the user is
    exactly as the person saw them. Once inactivated, or with another email, they are not, so it
    asks again. If someone puts them back as they were, it counts again until it expires.
    """
    token: str = make_token(database, admin, TokenScope.READ_WRITE)
    path: str = f"PATCH /users/{user.id}/inactivate"
    held: list[Request] = []

    async def main() -> tuple[dict[str, Any], list[str]]:
        """
        Hold the yes back, send it once or never, change the user, then send it.

        Returns:
            tuple[dict[str, Any], list[str]]: The last answer, and the API calls it took.
        """
        async with serving(transport, transport) as service_transport:

            async def hold(request: Request) -> Response:
                """
                Keep the request with the yes, and pass the others on.

                Args:
                    request (Request): The client's request.

                Returns:
                    Response: The answer; an empty one for what was kept.
                """
                if b'"requestState"' not in request.content:
                    return await service_transport.handle_async_request(request)

                held.append(request)

                return Response(503)

            async with connected(MockTransport(hold), token, Person()) as mcp:
                with raises(MCPError):
                    await mcp.call_tool("inactivate_user", {"user_id": user.id})

            async with AsyncClient(transport=service_transport) as http:

                async def send() -> dict[str, Any]:
                    """
                    Send the yes.

                    Returns:
                        dict[str, Any]: The result.
                    """
                    answer: Response = await http.post(
                        held[0].url, content=held[0].content, headers=held[0].headers
                    )

                    return answer.json()["result"]

                if change in {"the change itself", "put back"}:
                    assert (await send())["structuredContent"]["is_active"] is False

                if change == "put back":
                    service.reactivate_user(user.id)
                elif change == "email":
                    service.update_user(user.id, UserUpdate(email="outra@example.com"))

                transport.calls.clear()

                return await send(), transport.calls.copy()

    answer, calls = run(main)

    if change in {"nothing", "put back"}:
        assert calls.count(path) == 1
        assert answer["structuredContent"]["is_active"] is False
    else:
        assert path not in calls
        assert answer["resultType"] == "input_required"


# ─── The same server as over stdio ───────────────────────────────────────────


@mark.parametrize("mode", MODES)
def test_same_tools_and_texts_as_stdio(
    admin: UserResponse, database: Database, transport: RecordingTransport, mode: Mode
) -> None:
    """
    The tools, their texts and the server's instructions are the ones of the stdio server.
    """
    token: str = make_token(database, admin, TokenScope.READ_WRITE)

    async def everything(mcp: Client) -> tuple[str | None, list[Any]]:
        """
        Read what a host is told.

        Args:
            mcp (Client): The client.

        Returns:
            tuple[str | None, list[Any]]: The instructions and the tools.
        """
        listed: Any = await mcp.list_tools()

        assert (listed.cache_scope, listed.ttl_ms) == ("private", 0)

        return mcp.instructions, [tool.model_dump() for tool in listed.tools]

    async def stdio() -> Any:
        """
        Ask the server that has one token for all its life.

        Returns:
            Any: What a host is told.
        """
        async with Client(build_server(make_api(token, transport)), mode=mode) as mcp:
            return await everything(mcp)

    over_http: Any = drive(transport, token, everything, mode=mode)

    assert over_http == run(stdio)
    assert len(over_http[1]) == len(TOOLS) + len(WRITE_TOOLS)


@mark.parametrize("action", ["accept", "decline", "cancel"])
def test_confirmation_across_replicas(
    admin: UserResponse,
    user: UserResponse,
    database: Database,
    db: Connection,
    transport: RecordingTransport,
    action: Literal["accept", "decline", "cancel"],
) -> None:
    """
    On the real API, with the question asked by one replica and the answer sent to the other: only
    a yes inactivates the user.
    """
    person: Person = Person(action)
    result: CallToolResult = drive(
        transport,
        make_token(database, admin, TokenScope.READ_WRITE),
        lambda mcp: mcp.call_tool("inactivate_user", {"user_id": user.id}),
        person,
    )
    row: Any = db.execute("SELECT is_active FROM users WHERE email = 'bia@example.com'").fetchone()

    assert len(person.questions) == 1
    assert len(person.questions[0].splitlines()) == 3
    assert result.is_error is (action != "accept")
    assert bool(row[0]) is (action != "accept")


def test_older_protocol_cannot_confirm(
    admin: UserResponse, user: UserResponse, database: Database, transport: RecordingTransport
) -> None:
    """
    With no session there is no way to ask a host of the older protocol, so what needs a yes is
    refused, saying why. What needs none still works.
    """
    person: Person = Person()
    token: str = make_token(database, admin, TokenScope.READ_WRITE)

    async def scenario(mcp: Client) -> tuple[CallToolResult, CallToolResult]:
        """
        Try a change that asks and one that does not.

        Args:
            mcp (Client): The client.

        Returns:
            tuple[CallToolResult, CallToolResult]: Both results.
        """
        return (
            await mcp.call_tool("inactivate_user", {"user_id": user.id}),
            await mcp.call_tool("update_user", {"user_id": user.id, "name": "Bia Nunes"}),
        )

    refused, renamed = drive(transport, token, scenario, person, "legacy")

    assert "2026-07-28" in error_text(refused)
    assert "Nothing was changed" in error_text(refused)
    assert person.questions == []
    assert not [call for call in transport.calls if call.startswith("PATCH")]
    assert renamed.structured_content["name"] == "Bia Nunes"


def test_a_host_that_cannot_ask_gets_the_usual_refusal(
    admin: UserResponse, user: UserResponse, database: Database, transport: RecordingTransport
) -> None:
    """
    A host of the newer protocol with no elicitation gets the same refusal as over stdio.
    """
    result: CallToolResult = drive(
        transport,
        make_token(database, admin, TokenScope.READ_WRITE),
        lambda mcp: mcp.call_tool("inactivate_user", {"user_id": user.id}),
    )

    assert "does not support elicitation" in error_text(result)


def test_the_api_judges_the_token(transport: RecordingTransport) -> None:
    """
    A token the API does not know lists only the read-only tools, and a call says what to do,
    which is not what the stdio server says.
    """

    async def scenario(mcp: Client) -> tuple[set[str], CallToolResult]:
        """
        List the tools and call one.

        Args:
            mcp (Client): The client.

        Returns:
            tuple[set[str], CallToolResult]: The tools' names and the result.
        """
        return {t.name for t in (await mcp.list_tools()).tools}, await mcp.call_tool("whoami")

    names, result = drive(transport, UNKNOWN_TOKEN, scenario)

    assert names == TOOLS
    assert "refused your personal token" in error_text(result)
    assert "DUM_API_TOKEN" not in error_text(result)
    assert UNKNOWN_TOKEN not in error_text(result)


def test_unreachable_api_does_not_show_its_address() -> None:
    """
    Callers are told that the API is down, not where it is.
    """

    def refuse(request: Request) -> Response:
        """
        Fail as a refused connection.

        Args:
            request (Request): The request.

        Raises:
            ConnectError: Always.
        """
        raise ConnectError("connection refused", request=request)

    result: CallToolResult = drive(
        MockTransport(refuse),
        UNKNOWN_TOKEN,
        lambda mcp: mcp.call_tool("whoami"),
    )

    assert error_text(result).endswith("Cannot reach the API.")


# ─── The door ────────────────────────────────────────────────────────────────


@mark.parametrize(
    "authorization",
    [
        None,
        "",
        "Bearer",
        "Bearer ",
        f"Basic {UNKNOWN_TOKEN}",
        UNKNOWN_TOKEN,
        f"Bearer {UNKNOWN_TOKEN[:-1]}",
        f"Bearer {UNKNOWN_TOKEN}x",
        f"Bearer {UNKNOWN_TOKEN} x",
        "Bearer dum_inv_" + "x" * 43,
        "Bearer " + encode({"sub": "x", "role": "admin"}, "k" * 32, algorithm="HS256"),
    ],
)
@mark.parametrize("method", ["POST", "GET", "DELETE"])
def test_no_personal_token_is_a_401(authorization: str | None, method: str) -> None:
    """
    No token, or one that is not a whole personal token (a JWT, an invite), is a 401 that asks for
    a bearer token, and nothing reaches the API.
    """
    headers: dict[str, str] = {} if authorization is None else {"Authorization": authorization}
    response: Response = request(method, headers=headers)

    assert response.status_code == 401
    assert response.headers["www-authenticate"].startswith("Bearer ")
    assert "dum_" not in response.text


def test_a_token_in_the_url_is_not_a_token() -> None:
    """
    A token in the query string does not count: it would end in the logs on the way.
    """
    assert request(path=f"/mcp?access_token={UNKNOWN_TOKEN}").status_code == 401


@mark.parametrize(
    ("headers", "status"),
    [
        ({}, 200),
        ({"Host": "localhost:9000"}, 200),
        ({"Host": "[::1]:8001"}, 200),
        ({"Host": "mcp.example.com"}, 200),
        ({"Host": "mcp.example.com:8443", "Origin": "https://mcp.example.com"}, 200),
        ({"Origin": "http://localhost:3000"}, 200),
        ({"Host": "evil.example.com"}, 421),
        ({"Host": "mcp.example.com.evil.com"}, 421),
        ({"Host": "localhost.evil.com:8001"}, 421),
        ({"Origin": "https://evil.example.com"}, 403),
        ({"Origin": "http://mcp.example.com"}, 403),
        ({"Origin": "null"}, 403),
    ],
)
@mark.parametrize("version", [None, "2026-07-28"])
def test_host_and_origin(headers: dict[str, str], status: int, version: str | None) -> None:
    """
    Only this machine and the public names are accepted, in both protocols.
    """
    extra: dict[str, str] = {} if version is None else {"MCP-Protocol-Version": version}
    response: Response = request(headers=bearer() | headers | extra)

    # In the newer protocol the ping is not a whole request, which is checked after the headers.
    assert response.status_code == (400 if status == 200 and version else status)


@mark.parametrize("method", ["GET", "DELETE", "PUT"])
def test_only_post(method: str) -> None:
    """
    With no session there is no stream to hold open nor anything to delete.
    """
    response: Response = request(method, headers=bearer())

    assert response.status_code == 405
    assert response.headers["allow"] == "POST"


@mark.parametrize("version", [None, "2026-07-28"])
def test_a_large_body_is_refused(version: str | None) -> None:
    """
    A body over the limit is a 413, in both protocols.
    """
    extra: dict[str, str] = {} if version is None else {"MCP-Protocol-Version": version}
    body: bytes = b" " * (http_service.MAX_BODY_BYTES + 1)

    assert request(headers=bearer() | extra, content=body).status_code == 413


@mark.parametrize("mode", MODES)
def test_a_request_has_a_time_limit(monkeypatch: MonkeyPatch, mode: Mode) -> None:
    """
    An API that never ends an answer does not hold a request forever. The 504 warns that a change
    may have been made.
    """
    monkeypatch.setattr(http_service, "REQUEST_SECONDS", 0.2)
    cancelled: list[bool] = []

    async def hang(_: Request) -> Response:
        """
        Never answer.

        Args:
            _ (Request): The request.

        Returns:
            Response: Never.
        """
        try:
            await sleep_async(30)
        finally:
            cancelled.append(True)

        return Response(200)

    start: float = monotonic()
    body: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "whoami", "arguments": {}},
    }
    headers: dict[str, str] = bearer()

    if mode == "auto":
        body["params"]["_meta"] = {
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientCapabilities": {},
        }
        headers |= {
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "whoami",
        }

    response: Response = request(
        headers=headers, api=MockTransport(hang), content=dumps(body).encode()
    )

    assert response.status_code == 504
    assert "may have been made" in response.json()["error"]
    assert cancelled == [True]
    assert monotonic() - start < 5


def test_an_answer_that_started_is_cut(monkeypatch: MonkeyPatch) -> None:
    """
    Past the limit, an answer that already started gets no second one.
    """
    monkeypatch.setattr(http_service, "REQUEST_SECONDS", 0.05)
    sent: list[str] = []

    async def slow(scope: Any, receive: Any, send: Any) -> None:
        """
        Start an answer and never end it.

        Args:
            scope (Any): The scope.
            receive (Any): Not used.
            send (Any): Sends the start.
        """
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await sleep_async(30)

    async def main() -> None:
        """
        Run the middleware alone.
        """

        async def send(message: Any) -> None:
            """
            Record a message.

            Args:
                message (Any): The message.
            """
            sent.append(message["type"])

        async def receive() -> Any:
            """
            Receive nothing.

            Returns:
                Any: An empty request.
            """
            return {"type": "http.request"}

        await http_service.TimeLimitMiddleware(slow)({"type": "http"}, receive, send)

    run(main)

    assert sent == ["http.response.start"]


def test_health() -> None:
    """
    The probe needs no token, accepts the pod's own address as Host, and does not ask the API.
    """
    response: Response = request("GET", "/health", {"Host": "10.0.0.7:8001"})

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


# ─── Settings ────────────────────────────────────────────────────────────────


@fixture()
def service_env(monkeypatch: MonkeyPatch) -> MonkeyPatch:
    """
    An environment with only what the service requires.

    Args:
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

    Returns:
        MonkeyPatch: The same fixture, to set what the test needs.
    """
    for name in list(environ):
        if name.startswith(("DUM_API_", "DUM_MCP_")):
            monkeypatch.delenv(name)

    monkeypatch.setenv("DUM_MCP_STATE_KEY", STATE_KEY)

    return monkeypatch


def test_service_settings(service_env: MonkeyPatch) -> None:
    """
    The defaults keep the service on this machine, and the key stays out of the repr.
    """
    assert load_service_settings() == ServiceSettings(API_URL, STATE_KEY, "127.0.0.1", 8001, ())
    assert STATE_KEY not in repr(load_service_settings())

    service_env.setenv("DUM_API_URL", "https://api.example.com/")
    service_env.setenv("DUM_MCP_HOST", "0.0.0.0")
    service_env.setenv("DUM_MCP_PORT", "9000")
    service_env.setenv("DUM_MCP_ALLOWED_HOSTS", " MCP.example.com , mcp.test:8443,")

    assert load_service_settings() == ServiceSettings(
        "https://api.example.com", STATE_KEY, "0.0.0.0", 9000, ("mcp.example.com", "mcp.test:8443")
    )


@mark.parametrize(
    ("name", "value"),
    [
        ("DUM_API_TOKEN", UNKNOWN_TOKEN),
        ("DUM_API_PASSWORD", "Old@12345"),
        ("DUM_MCP_STATE_KEY", ""),
        ("DUM_MCP_STATE_KEY", "short-secret"),
        ("DUM_MCP_PORT", "70000"),
        ("DUM_MCP_ALLOWED_HOSTS", "https://mcp.example.com"),
        ("DUM_MCP_ALLOWED_HOSTS", "*.example.com"),
        ("DUM_MCP_ALLOWED_HOSTS", "mcp.example.com/mcp"),
        ("DUM_API_ALLOW_PRIVATE_HTTP", "yes"),
        ("DUM_API_URL", "http://api:8000"),
    ],
)
def test_service_settings_refused(service_env: MonkeyPatch, name: str, value: str) -> None:
    """
    A wrong value stops the service with an error that names the variable, and quotes no secret. A
    token of its own is one: the service would lend it to everybody.
    """
    service_env.setenv(name, value)

    with raises(ConfigurationError, match=name) as error:
        load_service_settings()

    if value and name in {"DUM_API_TOKEN", "DUM_API_PASSWORD", "DUM_MCP_STATE_KEY"}:
        assert value not in str(error.value)


@mark.parametrize(
    "host",
    [
        "api",
        "dum_api",
        "api.dum.svc",
        "api.dum.svc.cluster.local",
        "host.docker.internal",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.0.10",
        "[fd00::1]",
    ],
)
def test_private_http(service_env: MonkeyPatch, host: str) -> None:
    """
    Plain http to a private network works only when asked for.
    """
    url: str = f"http://{host}:8000"
    service_env.setenv("DUM_API_URL", url)

    with raises(ConfigurationError):
        load_service_settings()

    service_env.setenv("DUM_API_ALLOW_PRIVATE_HTTP", "true")

    assert load_service_settings().api_url == url


@mark.parametrize(
    "host",
    [
        "api.example.com",
        "api.svc.example.com",
        "svc.cluster.local.evil.com",
        "api.local",
        "8.8.8.8",
        "134744072",
        "0x08080808",
        "169.254.169.254",
        "[fe80::a9fe:a9fe]",
        "[::ffff:169.254.169.254]",
        "[fd00:ec2::254]",
        "[fd20:ce::254]",
        "metadata",
        "metadata.google.internal",
        "METADATA.google.internal",
        "instance-data",
        "instance-data.ec2.internal",
        "172.32.0.1",
        "0.0.0.0",
        "[2001:4860:4860::8888]",
        "api.example.com.",
    ],
)
def test_private_http_is_not_public_http(host: str) -> None:
    """
    Even when asked for, plain http never goes to a public name or address, however it is written,
    nor to the cloud's metadata address.
    """
    with raises(ConfigurationError, match="private network"):
        check_api_url(f"http://{host}", private_http=True)


# ─── The process ─────────────────────────────────────────────────────────────


def test_the_service_never_loads_the_api() -> None:
    """
    The service is a client of the API: it loads none of its layers.
    """
    code: str = (
        "import sys, dummy_user_manager._scripts.mcp_server_http\n"
        "print([name for name in sys.modules if name.startswith(("
        "'dummy_user_manager.api', 'dummy_user_manager.services', "
        "'dummy_user_manager.repositories', 'dummy_user_manager.db'))])"
    )
    result: Any = run_process([executable, "-c", code], capture_output=True, text=True, check=True)

    assert result.stdout.strip() == "[]"


def free_port() -> int:
    """
    Find a free port.

    Returns:
        int: The port.
    """
    with socket() as probe:
        probe.bind(("127.0.0.1", 0))

        return probe.getsockname()[1]


def test_real_process() -> None:
    """
    The real command, over a real socket: it answers the probe, refuses a call with no token, lets
    the request in progress finish when it is told to stop, and no token is in its log.
    """
    arrived: ThreadEvent = ThreadEvent()

    class SlowApi(BaseHTTPRequestHandler):
        """
        An API that takes a moment to refuse a token.
        """

        def do_GET(self) -> None:
            """
            Answer 401, late.
            """
            arrived.set()
            sleep(1)
            self.send_response(401)
            self.end_headers()

        def log_message(self, format: str, *args: Any) -> None:
            """
            Log nothing.

            Args:
                format (str): Not used.
                *args (Any): Not used.
            """

    api: ThreadingHTTPServer = ThreadingHTTPServer(("127.0.0.1", 0), SlowApi)
    Thread(target=api.serve_forever, daemon=True).start()
    port: int = free_port()
    url: str = f"http://127.0.0.1:{port}"
    kept: dict[str, str] = {k: v for k, v in environ.items() if not k.startswith("DUM_")}
    process: Popen[str] = Popen(
        [executable, "-m", "dummy_user_manager._scripts.mcp_server_http"],
        env=kept
        | {
            "DUM_API_URL": f"http://127.0.0.1:{api.server_port}",
            "DUM_MCP_STATE_KEY": STATE_KEY,
            "DUM_MCP_PORT": str(port),
        },
        stdout=PIPE,
        stderr=PIPE,
        text=True,
    )

    try:
        for _ in range(100):
            try:
                assert http_get(f"{url}/health").json() == {"status": "ok"}
                break
            except TransportError:
                sleep(0.1)
        else:
            raise AssertionError("the service did not start")

        call: dict[str, Any] = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "whoami", "arguments": {}},
        }

        assert http_post(f"{url}/mcp?t={UNKNOWN_TOKEN}", json=call).status_code == 401

        # The limit of the API: a lot of headers is refused by the server, before the token is read.
        # Sent by hand and left without an end, so that only their size can be what is wrong.
        assert http_get(f"{url}/health", headers={"X-Large": "a" * 8192}).status_code == 200

        with create_connection(("127.0.0.1", port), timeout=10) as client:
            client.sendall(b"GET /health HTTP/1.1\r\nHost: x\r\nX-Large: " + b"a" * 20_000)

            assert client.recv(64).startswith(b"HTTP/1.1 400 ")

        answers: list[Response] = []
        caller: Thread = Thread(
            target=lambda: answers.append(
                http_post(
                    f"{url}/mcp?t={UNKNOWN_TOKEN}", json=call, headers=ACCEPT | bearer(), timeout=10
                )
            )
        )
        caller.start()
        assert arrived.wait(10)
        process.send_signal(SIGTERM)
        caller.join(10)

        assert "refused your personal token" in answers[0].text

        out, err = process.communicate(timeout=10)
    finally:
        process.kill()
        api.shutdown()
        api.server_close()

    assert "MCP tool called" in err
    assert "Traceback" not in err
    assert "dum_pat_" not in out + err
    assert STATE_KEY not in out + err
