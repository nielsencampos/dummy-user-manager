"""
Go Matches Python Tests

The Go API against the Python one, on random requests that no case could list: half a Unicode
character in every text of every JSON body, bytes that are not UTF-8 in the filters, and broken
login forms (a multipart body is read by python-multipart in the Python API, and by a port of it in
the Go one, go/internal/api/multipart.go). Both APIs get the same request, on the rows of
api/cases/setup.json, and must give the same status, headers and body. A bump of FastAPI, Starlette,
Pydantic or python-multipart that changes one of these answers fails here.

They run only with `--api go`, as CI's go-test job runs them:
    uv run pytest tests/test_go_matches_python.py --api go
"""

from __future__ import annotations

from base64 import b64encode
from collections.abc import Iterator
from json import dumps, loads
from pathlib import Path
from typing import Any, Final
from urllib.parse import quote_from_bytes

from bcrypt import gensalt, hashpw
from fastapi.testclient import TestClient
from httpx2 import Client
from hypothesis import given
from hypothesis import strategies as st
from pytest import FixtureRequest, fixture, mark, skip
from yaml import safe_load

from dummy_user_manager.db import Connection

from . import test_contract
from .conftest import LiveTransport

ROOT: Final[Path] = Path(__file__).parents[1]
OPENAPI: Final[dict[str, Any]] = safe_load((ROOT / "api" / "openapi.yaml").read_text())
SETUP: Final[dict[str, Any]] = test_contract.SETUP
BIA: Final[dict[str, Any]] = next(u for u in SETUP["users"] if u["email"] == "bia@example.com")
# Python's answer is a 500 (see test_half_a_character_in_the_current_password).
SKIPPED_FIELDS: Final[set[str]] = {"current_password"}

connection = test_contract.connection
contract_client = test_contract.contract_client


@fixture(scope="module", autouse=True)
def only_with_go(request: FixtureRequest) -> None:
    """
    Skip these tests unless `--api go` was given: they need the Go API.

    Args:
        request (FixtureRequest): pytest's request fixture.
    """
    if request.config.getoption("--api") != "go":
        skip("compares the Go API with the Python one: run with --api go")


@fixture(scope="module")
def go_client(request: FixtureRequest, connection: Connection) -> Iterator[Client]:
    """
    A client of the Go API, on the database with the setup's rows. Bia's password gets a cheap hash,
    so that each login takes no time.

    Args:
        request (FixtureRequest): pytest's request fixture, for the Go API.
        connection (Connection): The connection with the setup's rows.

    Yields:
        Client: The client.
    """
    connection.execute(
        "UPDATE users SET password = %s WHERE email = %s",
        (hashpw(BIA["password"].encode(), gensalt(4)).decode(), BIA["email"]),
    )
    transport: LiveTransport = request.getfixturevalue("go_transport")

    with Client(base_url=f"http://127.0.0.1:{transport.port}") as client:
        yield client


def both_answer(
    connection: Connection, python: TestClient, go: Client, request: dict[str, Any]
) -> None:
    """
    Send a request to the Python API, then to the Go one, and compare the answers as the cases do.
    Bia's failed logins are reset first, so a wrong password never blocks her.

    Args:
        connection (Connection): The connection with the setup's rows.
        python (TestClient): The Python API.
        go (Client): The Go API.
        request (dict[str, Any]): The request, as a case writes it.
    """
    reset: str = "UPDATE users SET failed_login_attempts = 0, is_blocked = FALSE WHERE email = %s"

    connection.execute(reset, (BIA["email"],))
    expected: dict[str, Any] = test_contract.answer(test_contract.send(python, request))
    connection.execute(reset, (BIA["email"],))
    actual: dict[str, Any] = test_contract.answer(test_contract.send(go, request))

    assert dumps(actual, indent=1, sort_keys=True) == dumps(expected, indent=1, sort_keys=True), (
        dumps(request)
    )


def resolve(schema: dict[str, Any]) -> dict[str, Any]:
    """
    Follow a `$ref` of the OpenAPI schema.

    Args:
        schema (dict[str, Any]): A schema, maybe a reference.

    Returns:
        dict[str, Any]: The schema it points to.
    """
    if "$ref" in schema:
        return OPENAPI["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]

    return schema


def takes_text(schema: dict[str, Any]) -> bool:
    """
    Whether a property takes a text: a string, an enum, or either of them or null.

    Args:
        schema (dict[str, Any]): The property's schema.

    Returns:
        bool: True when a text is one of its values.
    """
    options: list[dict[str, Any]] = [resolve(option) for option in schema.get("anyOf", [schema])]

    return any(option.get("type") == "string" for option in options)


def json_bodies() -> list[tuple[str, str, dict[str, Any]]]:
    """
    Every route with a JSON body, with its path filled and the properties of its body.

    Returns:
        list[tuple[str, str, dict[str, Any]]]: Method, path and properties.
    """
    routes: list[tuple[str, str, dict[str, Any]]] = []

    for path, operations in OPENAPI["paths"].items():
        for method, operation in operations.items():
            content: dict[str, Any] = operation.get("requestBody", {}).get("content", {})

            if "application/json" in content:
                schema: dict[str, Any] = resolve(content["application/json"]["schema"])
                routes.append(
                    (method.upper(), path.replace("{user_id}", BIA["id"]), schema["properties"])
                )

    return routes


JSON_BODIES: Final[list[tuple[str, str, dict[str, Any]]]] = json_bodies()


def texts_with_half_a_character() -> st.SearchStrategy[str]:
    """
    Texts with at least one lone surrogate that JSON keeps alone: a high one followed by a low one
    is a whole character.

    Returns:
        st.SearchStrategy[str]: The texts.
    """
    halves: st.SearchStrategy[str] = st.integers(0xD800, 0xDFFF).map(chr)

    return (
        st.tuples(st.text(max_size=10), halves, st.text(max_size=10), halves | st.just(""))
        .map("".join)
        .filter(lambda text: any(0xD800 <= ord(c) <= 0xDFFF for c in loads(dumps(text))))
    )


@st.composite
def json_requests(draw: st.DrawFn) -> dict[str, Any]:
    """
    A request to a route with a JSON body, as the admin, with half a character in at least one of
    its texts, so that none of them changes anything. The other properties are left out, valid, or
    of any other kind.

    Args:
        draw (st.DrawFn): Hypothesis's draw.

    Returns:
        dict[str, Any]: The request, as a case writes it.
    """
    method, path, properties = draw(st.sampled_from(JSON_BODIES))
    texts: list[str] = [
        name
        for name, schema in properties.items()
        if takes_text(schema) and name not in SKIPPED_FIELDS
    ]
    broken: list[str] = draw(st.lists(st.sampled_from(texts), min_size=1, unique=True))
    body: dict[str, Any] = {}

    for name, schema in properties.items():
        if name in broken:
            body[name] = draw(texts_with_half_a_character())
        elif name not in SKIPPED_FIELDS:
            value: Any = draw(
                st.sampled_from(["<absent>", *schema.get("examples", [])])
                | st.none()
                | st.integers(-2, 400)
                | st.text(max_size=12)
            )

            if value != "<absent>":
                body[name] = value

    return {"method": method, "path": path, "as": "admin", "json": body}


@given(request=json_requests())
def test_half_a_character_in_json(
    connection: Connection, contract_client: TestClient, go_client: Client, request: dict[str, Any]
) -> None:
    """
    Half a character in any text of a JSON body gets the same 422 from both APIs: `string_unicode`
    in most fields, the email's own `value_error`.

    Args:
        connection (Connection): The connection with the setup's rows.
        contract_client (TestClient): The Python API.
        go_client (Client): The Go API.
        request (dict[str, Any]): The request.
    """
    both_answer(connection, contract_client, go_client, request)


@mark.xfail(
    strict=True,
    reason=(
        "Known bug, reported: the Python API takes half a character in current_password, and "
        "bcrypt raises on it (a 500); the Go API refuses it with a 422."
    ),
)
def test_half_a_character_in_the_current_password(
    connection: Connection, contract_client: TestClient, go_client: Client
) -> None:
    """
    Half a character in the current password, with a valid new password.

    Args:
        connection (Connection): The connection with the setup's rows.
        contract_client (TestClient): The Python API.
        go_client (Client): The Go API.
    """
    request: dict[str, Any] = {
        "method": "PUT",
        "path": "/users/me/password",
        "as": "user",
        "json": {"current_password": "User@12345\ud800", "new_password": "New@123456"},
    }

    both_answer(connection, contract_client, go_client, request)


@given(
    filters=st.lists(
        st.tuples(
            st.sampled_from(["name", "email", "limit", "offset", "is_active", "other"]),
            st.binary(max_size=8),
        ),
        max_size=4,
    )
)
def test_filters_that_are_not_utf8(
    connection: Connection, contract_client: TestClient, go_client: Client, filters: list[Any]
) -> None:
    """
    Any bytes, escaped, in the query of the list of users: what is not UTF-8 becomes U+FFFD in both.

    Args:
        connection (Connection): The connection with the setup's rows.
        contract_client (TestClient): The Python API.
        go_client (Client): The Go API.
        filters (list[Any]): Names and values.
    """
    query: str = "&".join(f"{name}={quote_from_bytes(value)}" for name, value in filters)

    both_answer(
        connection,
        contract_client,
        go_client,
        {"method": "GET", "path": f"/users?{query}", "as": "admin"},
    )


# The pieces of a login form. Each list has what Starlette and python-multipart treat apart.
FIELD_NAMES: Final[list[str]] = ["username", "password", "grant_type", "scope", "", "x", "Password"]
FIELD_VALUES: Final[list[bytes]] = [
    BIA["email"].encode(),
    BIA["password"].encode(),
    b"Wrong@1234",
    b"password",
    b"",
    "bia@exämple.com".encode(),
    "bia@exämple.com".encode("latin-1"),
    b"\xed\xa0\x80",
]
CHARSETS: Final[list[str]] = [
    "utf-8",
    "UTF8",
    "u8",
    "utf - 8",
    "utf.8",
    "latin-1",
    "ISO_8859-1",
    "l1",
    "us-ascii",
    "ansi_x3.4-1968",
    "iso_646.irv:1991",
    "ascii",
    "nothing",
    "",
]
BOUNDARIES: Final[list[str]] = ["XX", "a", "", "-", "x" * 256, "x" * 257, "b c"]


@st.composite
def dispositions(draw: st.DrawFn) -> bytes:
    """
    A Content-Disposition value: of a field, a file, or broken.

    Args:
        draw (st.DrawFn): Hypothesis's draw.

    Returns:
        bytes: The value.
    """
    kind: str = draw(st.sampled_from(["form-data", "attachment", "", "FORM-DATA"]))
    name: str = draw(st.sampled_from(FIELD_NAMES))
    parameters: list[str] = draw(
        st.lists(
            st.sampled_from(
                [
                    f'name="{name}"',
                    f"name={name}",
                    f" NAME = {name}",
                    f"name*=utf-8''{name}",
                    "name",
                    'filename=""',
                    'filename="a.txt"',
                    'filename="C:\\"',
                    "filename",
                    'x="a;b"',
                    '"',
                ]
            ),
            max_size=3,
        )
    )

    return "; ".join([kind, *parameters]).encode()


@st.composite
def parts(draw: st.DrawFn) -> bytes:
    """
    One part of a multipart body, from its headers to its content, without its boundary.

    Args:
        draw (st.DrawFn): Hypothesis's draw.

    Returns:
        bytes: The part.
    """
    separator: bytes = draw(st.sampled_from([b": ", b":", b":  ", b": \t"]))
    headers: list[bytes] = draw(
        st.lists(
            dispositions().map(lambda value: b"Content-Disposition" + separator + value)
            | st.sampled_from(
                [
                    b"content-disposition" + separator + b'form-data; name="password"',
                    b"Content-Type: text/plain",
                    b"X-Other: 1",
                    b"Bad Header: 1",
                    b": empty name",
                    b"No-Colon",
                ]
            ),
            max_size=3,
        )
    )
    value: bytes = draw(st.sampled_from(FIELD_VALUES) | st.binary(max_size=6))

    return b"".join(header + b"\r\n" for header in headers) + b"\r\n" + value


@st.composite
def multipart_bodies(draw: st.DrawFn, boundary: str) -> bytes:
    """
    A multipart body: the username and password, other parts, and broken ends.

    Args:
        draw (st.DrawFn): Hypothesis's draw.
        boundary (str): The boundary of the Content-Type.

    Returns:
        bytes: The body.
    """
    delimiter: bytes = b"--" + boundary.encode()
    good: list[bytes] = [
        f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode() + value
        for name, value in (
            ("username", BIA["email"].encode()),
            ("password", BIA["password"].encode()),
        )
    ]
    pieces: list[bytes] = draw(st.permutations(good + draw(st.lists(parts(), max_size=3))))
    after: list[bytes] = [
        draw(st.sampled_from([b"\r\n", b" \r\n", b"\t \r\n", b" x\r\n", b"\r", b"-x\r\n"]))
        for _ in pieces
    ]
    start: bytes = draw(st.sampled_from([b"", b"\r\n", b"\r\nxyz", b"junk", b"\n-"]))
    end: bytes = draw(
        st.sampled_from([b"\r\n" + delimiter + b"--", b"\r\n" + delimiter + b"--\r\nafter", b""])
    )
    body: bytes = start + b"".join(
        delimiter + gap + piece + b"\r\n" for gap, piece in zip(after, pieces, strict=True)
    )
    body = body[:-2] + end if end else body

    # Then, sometimes, a cut, or a byte added or removed somewhere.
    if draw(st.booleans()):
        at: int = draw(st.integers(0, len(body)))
        change: str = draw(st.sampled_from(["cut", "add", "remove"]))
        added: bytes = draw(st.sampled_from([b"\r", b"\n", b"-", b" ", b"\x00", b"\xff"]))
        body = {
            "cut": body[:at],
            "add": body[:at] + added + body[at:],
            "remove": body[:at] + body[at + 1 :],
        }[change]

    return body


@st.composite
def login_forms(draw: st.DrawFn) -> dict[str, Any]:
    """
    A login, as a multipart or urlencoded form, with a Content-Type that is not always right.

    Args:
        draw (st.DrawFn): Hypothesis's draw.

    Returns:
        dict[str, Any]: The request, as a case writes it.
    """
    boundary: str = draw(st.sampled_from(BOUNDARIES))
    quoted: str = draw(st.sampled_from([boundary, f'"{boundary}"']))
    kind: str = draw(
        st.sampled_from(
            [
                "multipart/form-data",
                "Multipart/Form-Data",
                "multipart/form-data \t; x",
                "multipart/form-data ;",
                "application/x-www-form-urlencoded",
                "application/x-www-form-urlencoded; x",
                "text/plain",
            ]
        )
    )
    parameters: list[str] = draw(
        st.lists(
            st.sampled_from(
                [
                    f"boundary={quoted}",
                    f"Boundary = {quoted}",
                    f"boundary*={boundary}",
                    "boundary",
                    *(f"charset={charset}" for charset in CHARSETS),
                    'x="a;b"',
                ]
            ),
            max_size=3,
        )
    )
    content_type: str = "; ".join([kind, *parameters])

    if "urlencoded" in kind:
        body: bytes = draw(
            st.sampled_from(
                [
                    b"username=bia%40example.com&password=User%4012345",
                    b"username=bia%40example.com&password=Wrong%401234",
                    b"",
                ]
            )
        )
    else:
        body = draw(multipart_bodies(boundary))

    return {
        "method": "POST",
        "path": "/auth/token",
        "headers": {"Content-Type": content_type},
        "base64": b64encode(body).decode(),
    }


@given(request=login_forms())
def test_broken_login_forms(
    connection: Connection, contract_client: TestClient, go_client: Client, request: dict[str, Any]
) -> None:
    """
    A login form, whole or broken anywhere, gets the same answer from both APIs: a login, a 400 of
    the parser, a 422 for what it dropped or took as a file, or a 401.

    Args:
        connection (Connection): The connection with the setup's rows.
        contract_client (TestClient): The Python API.
        go_client (Client): The Go API.
        request (dict[str, Any]): The request.
    """
    both_answer(connection, contract_client, go_client, request)
