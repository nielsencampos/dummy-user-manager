"""
Contract Tests

The frozen behavior of the API: `api/openapi.yaml` is the app's OpenAPI schema, and each case in
`api/cases/` is a request with the exact answer the app gives. The Go API reads the same files, so
neither may change without the other (see docs/contract.md).

After a change that is meant, record the answers again and review the diff:
    uv run pytest tests/test_contract.py --record-cases
"""

from __future__ import annotations

from base64 import b64decode
from collections.abc import Iterator
from datetime import datetime
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from json import dumps, loads
from pathlib import Path
from re import Pattern, compile, escape, findall, sub
from types import ModuleType
from typing import Any, Final
from uuid import UUID

from fastapi.testclient import TestClient
from httpx2 import Client, MockTransport, Response
from pytest import FixtureRequest, fixture, mark
from yaml import safe_load

from dummy_user_manager.api.dependencies import (
    get_auth_settings,
    get_breach_check_mode,
    get_db,
    get_pwned_passwords_client,
)
from dummy_user_manager.api.docs import PAGES, ROUTES
from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.core import BreachCheckMode
from dummy_user_manager.db import Connection
from dummy_user_manager.main import app

from .conftest import TEST_SETTINGS, PwnedRange, database_on, open_connection

ROOT: Final[Path] = Path(__file__).parents[1]
CASES: Final[Path] = ROOT / "api" / "cases"
SETUP: Final[dict[str, Any]] = loads((CASES / "setup.json").read_text())
PLACEHOLDERS: Final[dict[str, Pattern[str]]] = {
    name: compile(pattern) for name, pattern in SETUP["placeholders"].items()
}
BASE_URL: Final[str] = "http://testserver"
# Each server writes these its own way.
IGNORED_HEADERS: Final[set[str]] = {"connection", "content-length", "date", "server"}
ANY_BODY: Final[str] = "<any>"

# Declared answers no single request can produce. 503 has its own tests (test_errors.py). FastAPI
# declares a 422 for any route with a parameter, but a path id is any text, so none is ever invalid.
UNREACHABLE: Final[set[str]] = {
    "GET /health/ready 503",
    "GET /users/{user_id} 422",
    "DELETE /users/{user_id} 422",
    "PATCH /users/{user_id}/inactivate 422",
    "PATCH /users/{user_id}/reactivate 422",
    "PATCH /users/{user_id}/unblock 422",
    "POST /users/{user_id}/invite 422",
    "DELETE /users/me/tokens/{token_id} 422",
}

HOW_TO_EXPORT: Final[str] = (
    "The Python API and api/openapi.yaml differ. If the change is meant, export the contract "
    "again with `uv run python scripts/export_openapi.py` and review the diff: the Go API has to "
    "follow it."
)
HOW_TO_RECORD: Final[str] = (
    "The answer differs from the one recorded in api/cases/. If the change is meant, record it "
    "again with `uv run pytest tests/test_contract.py --record-cases` and review the diff: the Go "
    "API has to follow it."
)


def load_cases() -> dict[str, list[dict[str, Any]]]:
    """
    Read every case.

    Returns:
        dict[str, list[dict[str, Any]]]: The cases of each file, by file name.
    """
    return {
        path.name: loads(path.read_text())
        for path in sorted(CASES.glob("*.json"))
        if path.name != "setup.json"
    }


ALL_CASES: Final[dict[str, list[dict[str, Any]]]] = load_cases()


def write_cases(path: Path, cases: list[dict[str, Any]]) -> None:
    """
    Write a file of cases: one line for the name, one for the request and one for the response, so
    a diff shows what changed. Characters outside ASCII are escaped, since many are invisible.

    Args:
        path (Path): The file.
        cases (list[dict[str, Any]]): Its cases.
    """
    blocks: list[str] = [
        "  {\n" + ",\n".join(f"    {dumps(k)}: {dumps(v)}" for k, v in case.items()) + "\n  }"
        for case in cases
    ]
    path.write_text("[\n" + ",\n".join(blocks) + "\n]\n")


def known_strings(value: Any) -> Iterator[str]:
    """
    Go through every string inside a JSON value.

    Args:
        value (Any): The value.

    Yields:
        str: Each string.
    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, list | dict):
        for item in value.values() if isinstance(value, dict) else value:
            yield from known_strings(item)


def generalize(value: Any, known: set[str]) -> Any:
    """
    Replace what differs on every run (a new id, time or token) with its placeholder.

    Args:
        value (Any): A response body.
        known (set[str]): The strings of the setup, which are always the same.

    Returns:
        Any: The body to record or compare.
    """
    if isinstance(value, dict):
        return {key: generalize(item, known) for key, item in value.items()}
    if isinstance(value, list):
        return [generalize(item, known) for item in value]
    if isinstance(value, str) and value not in known:
        for name, pattern in PLACEHOLDERS.items():
            if pattern.fullmatch(value):
                return name

    return value


KNOWN: Final[set[str]] = set(known_strings(SETUP))


def answer(response: Response) -> dict[str, Any]:
    """
    Describe a response as the cases do.

    Args:
        response (Response): The response.

    Returns:
        dict[str, Any]: The status, the headers that are not the setup's (null for one that is
            missing) and the body, when there is one.
    """
    headers: dict[str, str | None] = {
        name: value for name, value in response.headers.items() if name not in IGNORED_HEADERS
    }

    if "allow" in headers:  # a set in Starlette, in no particular order
        headers["allow"] = ", ".join(sorted(response.headers["allow"].split(", ")))

    different: dict[str, str | None] = {
        name: value for name, value in headers.items() if SETUP["headers"].get(name) != value
    }
    different |= {name: None for name in SETUP["headers"] if name not in headers}
    described: dict[str, Any] = {"status": response.status_code}

    if different:
        described["headers"] = dict(sorted(different.items()))
    if response.content:
        is_json: bool = headers.get("content-type") == "application/json"
        described["body"] = generalize(response.json(), KNOWN) if is_json else response.text

    return described


def send(client: Client, request: dict[str, Any]) -> Response:
    """
    Send the request of a case, exactly as it is written.

    Args:
        client (Client): The client: the app's, or one of the Go API (test_go_matches_python.py).
        request (dict[str, Any]): The request.

    Returns:
        Response: The answer.
    """
    headers: dict[str, str] = {}
    content: bytes | None = None

    if "as" in request:
        headers["Authorization"] = SETUP["authorization"][request["as"]]
    if "json" in request:
        headers["Content-Type"] = "application/json"
        content = dumps(request["json"]).encode()
    elif "body" in request:
        content = request["body"].encode() * request.get("times", 1)
    elif "base64" in request:
        content = b64decode(request["base64"])

    return client.request(
        request["method"],
        request["path"],
        content=content,
        headers=headers | request.get("headers", {}),
        follow_redirects=False,
    )


def typed(name: str, value: Any) -> Any:
    """
    Give a value of the setup the type its column takes, in either database.

    Args:
        name (str): The column.
        value (Any): The value, as JSON has it.

    Returns:
        Any: An id as a UUID, a time as a datetime, and the rest as it is.
    """
    if value is not None and name.endswith("_at"):
        return datetime.fromisoformat(value)

    return UUID(value) if name in {"id", "user_id"} else value


def insert_setup(connection: Connection) -> None:
    """
    Insert the rows every case starts from.

    Args:
        connection (Connection): A connection to the empty test database.
    """
    for query, rows in (
        (
            "INSERT INTO users (id, name, email, password, role, is_active, is_blocked, "
            "is_pending, created_at, updated_at) VALUES (%(id)s, %(name)s, %(email)s, "
            "%(password_hash)s, %(role)s, %(is_active)s, %(is_blocked)s, %(is_pending)s, "
            "%(created_at)s, %(updated_at)s)",
            SETUP["users"],
        ),
        (
            "INSERT INTO personal_access_tokens (id, user_id, name, token_hash, scope, "
            "created_at, expires_at, last_used_at, revoked_at) VALUES (%(id)s, %(user_id)s, "
            "%(name)s, %(hash)s, %(scope)s, %(created_at)s, %(expires_at)s, %(last_used_at)s, "
            "%(revoked_at)s)",
            [
                token | {"hash": sha256(token["token"].encode()).hexdigest()}
                for token in SETUP["personal_tokens"]
            ],
        ),
        (
            "INSERT INTO refresh_tokens (token_hash, user_id, expires_at, revoked_at) "
            "VALUES (%(hash)s, %(user_id)s, %(expires_at)s, %(revoked_at)s)",
            [
                token | {"hash": sha256(token["token"].encode()).hexdigest()}
                for token in SETUP["refresh_tokens"]
            ],
        ),
        (
            "INSERT INTO user_invites (user_id, invite_hash, expires_at) "
            "VALUES (%(user_id)s, %(hash)s, %(expires_at)s)",
            [
                invite | {"hash": sha256(invite["invite"].encode()).hexdigest()}
                for invite in SETUP["invites"]
            ],
        ),
    ):
        for row in rows:
            connection.execute(query, {name: typed(name, value) for name, value in row.items()})


@fixture(scope="module")
def connection(database_url: str) -> Iterator[Connection]:
    """
    A connection to the test database, which holds the rows of the setup. The tables are emptied
    after the last case.

    Args:
        database_url (str): The session's database URL.

    Yields:
        Connection: The connection.
    """
    with open_connection(database_url) as connection:
        insert_setup(connection)

        try:
            yield connection
        finally:
            connection.execute("DELETE FROM users")


@fixture(scope="module")
def contract_client(connection: Connection) -> Iterator[TestClient]:
    """
    A client of the real app, on the rows and the settings of the setup.

    Args:
        connection (Connection): The connection with the setup's rows.

    Yields:
        TestClient: The client. It answers 500 as a server would, instead of raising in the test.
    """
    pwned_range: PwnedRange = PwnedRange()
    pwned_range.breached = set(SETUP["breached_passwords"])
    pwned: PwnedPasswordsClient = PwnedPasswordsClient(MockTransport(pwned_range))
    database: Any = database_on(connection)

    app.dependency_overrides[get_db] = lambda: database
    app.dependency_overrides[get_auth_settings] = lambda: TEST_SETTINGS
    app.dependency_overrides[get_pwned_passwords_client] = lambda: pwned
    app.dependency_overrides[get_breach_check_mode] = lambda: BreachCheckMode.ENFORCE

    yield TestClient(app, base_url=BASE_URL, raise_server_exceptions=False)

    app.dependency_overrides.clear()
    pwned.close()


@fixture(scope="module")
def recording(request: FixtureRequest) -> Iterator[bool]:
    """
    Whether --record-cases was given: the cases are then written back with the answers the app
    gives now.

    Args:
        request (FixtureRequest): pytest's request fixture.

    Yields:
        bool: True when recording.
    """
    is_recording: bool = bool(request.config.getoption("--record-cases"))

    yield is_recording

    if is_recording:
        for name, cases in ALL_CASES.items():
            write_cases(CASES / name, cases)


@mark.parametrize(
    "case",
    [case for cases in ALL_CASES.values() for case in cases],
    ids=[f"{name}: {case['name']}" for name, cases in ALL_CASES.items() for case in cases],
)
def test_case(
    case: dict[str, Any],
    connection: Any,
    contract_client: TestClient,
    recording: bool,
) -> None:
    """
    The app answers a request exactly as recorded: status, headers and body. What the request
    wrote is undone.

    Args:
        case (dict[str, Any]): The case.
        connection (Any): The connection with the setup's rows.
        contract_client (TestClient): The client.
        recording (bool): Whether to record the answer instead of checking it.
    """
    with connection.transaction(force_rollback=True):
        for request in case.get("before", []):
            response: Response = send(contract_client, request)

            if "status" in request:  # one that must fail
                assert response.status_code == request["status"]
            else:
                assert response.is_success

        actual: dict[str, Any] = answer(send(contract_client, case["request"]))

    expected: dict[str, Any] = case.get("response", {})

    if expected.get("body") == ANY_BODY:
        actual["body"] = ANY_BODY
    if recording:
        case["response"] = actual

        return

    # Compared as JSON text: Python takes 1, 1.0 and True for equal. The order of keys is free.
    assert dumps(actual, indent=1, sort_keys=True) == dumps(expected, indent=1, sort_keys=True), (
        HOW_TO_RECORD
    )


def test_case_names_are_unique() -> None:
    """
    No two cases share a name, in any file, so a failure points at one of them.
    """
    names: list[str] = [case["name"] for cases in ALL_CASES.values() for case in cases]

    assert sorted(names) == sorted(set(names))


def operation_of(request: dict[str, Any]) -> str | None:
    """
    Find the route a request reaches.

    Args:
        request (dict[str, Any]): The request of a case.

    Returns:
        str | None: The method and path of the operation, or None when no route takes it.
    """
    path: str = request["path"].partition("?")[0]
    # The paths are in the order of the routes, so /users/me comes before /users/{user_id}.
    for template, methods in app.openapi()["paths"].items():
        pattern: str = sub(r"\\\{\w+\\\}", "[^/]+", escape(template))

        if request["method"].lower() in methods and compile(pattern).fullmatch(path):
            return f"{request['method']} {template}"

    return None


def test_every_declared_answer_has_a_case() -> None:
    """
    For each route, every status the schema declares is in some case, and so is a 422 for every
    field of its body and every query parameter. A new route, status or field needs its cases.
    """
    answers: set[str] = set()
    refused: set[str] = set()

    for case in (case for cases in ALL_CASES.values() for case in cases):
        operation: str | None = operation_of(case["request"])
        status: int = case["response"]["status"]
        answers.add(f"{operation} {status}")

        if status == 422 and isinstance(case["response"]["body"]["detail"], list):
            refused |= {
                f"{operation} {error['loc'][-1]}" for error in case["response"]["body"]["detail"]
            }

    schema: dict[str, Any] = app.openapi()
    declared: set[str] = set()
    fields: set[str] = set()

    for path, methods in schema["paths"].items():
        for method, operation_schema in methods.items():
            operation = f"{method.upper()} {path}"
            declared |= {f"{operation} {status}" for status in operation_schema["responses"]}
            fields |= {
                f"{operation} {parameter['name']}"
                for parameter in operation_schema.get("parameters", [])
                if parameter["in"] == "query"
            }

            for content in operation_schema.get("requestBody", {}).get("content", {}).values():
                model: str = content["schema"]["$ref"].rsplit("/", 1)[-1]
                fields |= {
                    f"{operation} {name}"
                    for name in schema["components"]["schemas"][model]["properties"]
                }

    assert declared - UNREACHABLE - answers == set()
    assert UNREACHABLE & answers == set()
    assert fields - refused == NEVER_REFUSED


# Any text is accepted there, and a form and a query only carry text.
NEVER_REFUSED: Final[set[str]] = {
    "GET /users name",
    "GET /users email",
    "POST /auth/token scope",
    "POST /auth/token client_id",
    "POST /auth/token client_secret",
}


def load_exporter() -> ModuleType:
    """
    Import scripts/export_openapi.py, which is not in a package.

    Returns:
        ModuleType: The module.
    """
    spec: Any = spec_from_file_location("export_openapi", ROOT / "scripts" / "export_openapi.py")
    module: ModuleType = module_from_spec(spec)
    spec.loader.exec_module(module)

    return module


def test_openapi_is_the_contract() -> None:
    """
    api/openapi.yaml, and the JSON that the Go API serves, say what the app's schema says, whatever
    the app's version.
    """
    exporter: ModuleType = load_exporter()
    committed: str = exporter.CONTRACT.read_text(encoding="utf-8")
    committed_json: str = exporter.GO_CONTRACT.read_text(encoding="utf-8")

    assert safe_load(committed) == exporter.contract(), HOW_TO_EXPORT
    assert committed == exporter.render(exporter.contract()), HOW_TO_EXPORT
    assert committed_json == exporter.render_json(exporter.contract()), HOW_TO_EXPORT


def test_both_apis_have_the_same_pages() -> None:
    """
    The pages of the documentation are the same files in both APIs. Every script has an exact
    version and a hash, since people type their password there.
    """
    exporter: ModuleType = load_exporter()
    pages: dict[str, str] = {path.name: path.read_text() for path in PAGES.glob("*.html")}

    assert pages == {path.name: path.read_text() for path in exporter.GO_PAGES.glob("*.html")}
    assert set(pages) == set(ROUTES.values())

    for page in pages.values():
        scripts: list[str] = findall(r'="https://\S+@\d+\.\d+\.\d+/\S+"\s+integrity="sha384-', page)

        assert scripts
        assert len(scripts) == page.count("https://")
