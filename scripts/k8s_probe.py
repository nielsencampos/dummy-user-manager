"""
Kubernetes Probe

What scripts/k8s_netpol_check.sh runs inside the cluster, in the MCP server's image, which has every
library this needs. It is passed to `python -c`, so no image has it.

    probe.py check          what a pod reaches: one check per line of stdin, all at the same time,
                            as EXPECTED|KIND|TARGET|NAME
    probe.py users API MCP  the API and the MCP server used for real, as the admin whose email and
                            password are the two lines of stdin

Each check prints PASS or FAIL, its name and what was found. A check that breaks is a FAIL, never a
"blocked".
"""

from __future__ import annotations

import secrets
import socket
import sys
from asyncio import run
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Final

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import ElicitResult

TIMEOUT_SECONDS: Final[float] = 4.0
# One in thousands of breached passwords that still pass the rules of the API.
BREACHED_PASSWORD: Final[str] = "Password1!"
# A question to a DNS server: the address of example.com.
DNS_QUERY: Final[bytes] = (
    b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00\x07example\x03com\x00\x00\x01\x00\x01"
)


def report(name: str, passed: bool, found: object) -> None:
    """
    Print the result of a check.

    Args:
        name (str): What was checked.
        passed (bool): Whether it is what it should be.
        found (object): What was found.
    """
    print(f"{'PASS' if passed else 'FAIL'}  {name:<70} {found}", flush=True)


def resolve(host: str) -> str:
    """
    Resolve a name, through the DNS of the cluster.

    Args:
        host (str): The name.

    Returns:
        str: Its addresses.
    """
    found: list[Any] = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)

    return ", ".join(sorted({str(entry[4][0]) for entry in found}))


def connect(target: str) -> str:
    """
    Open a TCP connection.

    Args:
        target (str): HOST,PORT: a comma, since an IPv6 address has colons.

    Returns:
        str: That it connected.
    """
    host, port = target.split(",")

    socket.create_connection((host, int(port)), timeout=TIMEOUT_SECONDS).close()

    return "connected"


def ask_dns(host: str) -> str:
    """
    Send a question to a DNS server over UDP, which has no connection to open.

    Args:
        host (str): The server's address.

    Returns:
        str: That it answered.
    """
    family: int = socket.AF_INET6 if ":" in host else socket.AF_INET

    with socket.socket(family, socket.SOCK_DGRAM) as client:
        client.settimeout(TIMEOUT_SECONDS)
        client.sendto(DNS_QUERY, (host, 53))
        client.recv(512)

    return "answered"


def get(url: str) -> str:
    """
    Send a GET.

    Args:
        url (str): The URL.

    Returns:
        str: The status of the answer.

    Raises:
        OSError: If there was no answer.
    """
    try:
        return str(httpx2.get(url, timeout=10).status_code)
    except httpx2.TransportError as error:
        raise OSError(repr(error)) from error


PROBES: Final[dict[str, Callable[[str], str]]] = {
    "dns": resolve,
    "tcp": connect,
    "udp": ask_dns,
    "http": get,
}


def check(line: str) -> tuple[str, bool, str]:
    """
    Make one check.

    Args:
        line (str): EXPECTED|KIND|TARGET|NAME, where EXPECTED is reach, block or a status.

    Returns:
        tuple[str, bool, str]: Its name, whether it passed and what was found.
    """
    expected, kind, target, name = line.split("|")

    try:
        found: str = PROBES[kind](target)
    except OSError as error:
        return name, expected == "block", f"blocked ({error})"

    return name, expected in {"reach", found}, found


def new_user(password: str) -> dict[str, str]:
    """
    Make up a user.

    Args:
        password (str): Their password.

    Returns:
        dict[str, str]: The body of POST /users.
    """
    email: str = f"netpol-{secrets.token_hex(6)}@example.com"

    return {"name": "Netpol Check", "email": email, "password": password}


async def use(api_url: str, mcp_url: str, email: str, password: str) -> None:
    """
    Log in, create users and then change one through the MCP server, with a question in the middle.

    Args:
        api_url (str): The API.
        mcp_url (str): The MCP server.
        email (str): The admin's email.
        password (str): The admin's password.
    """
    form: dict[str, str] = {"username": email, "password": password}

    async with httpx2.AsyncClient(base_url=api_url, timeout=20) as api:
        login: httpx2.Response = await api.post("/auth/token", data=form)

        report("end to end: admin login", login.status_code == 200, login.status_code)
        login.raise_for_status()
        api.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

        refused: httpx2.Response = await api.post("/users", json=new_user(BREACHED_PASSWORD))
        created: httpx2.Response = await api.post(
            "/users", json=new_user(f"Aa1!{secrets.token_hex(12)}")
        )
        token: httpx2.Response = await api.post(
            "/users/me/tokens", json={"name": "Netpol check", "scope": "read:write"}
        )

        report(
            "end to end: create user, breached password",
            refused.status_code == 422,
            refused.status_code,
        )
        report(
            "end to end: create user, strong password",
            created.status_code == 201,
            created.status_code,
        )

    questions: list[str] = []

    async def accept(context: Any, params: Any) -> ElicitResult:
        """
        Answer yes, as the person in front of an MCP host.

        Args:
            context (Any): The client's context, not used.
            params (Any): The question.

        Returns:
            ElicitResult: The answer.
        """
        questions.append(params.message)

        return ElicitResult(action="accept", content={})

    # A new connection for each request, so that the Service sends them to either replica.
    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token.json()['token']}"},
        limits=httpx2.Limits(max_keepalive_connections=0),
        timeout=20,
    ) as http:
        streams: Any = streamable_http_client(f"{mcp_url}/mcp", http_client=http)

        async with Client(streams, elicitation_callback=accept) as mcp:
            states: list[bool] = []

            for tool in ("inactivate_user", "reactivate_user") * 3:
                answer: Any = await mcp.call_tool(tool, {"user_id": created.json()["id"]})
                states.append(not answer.is_error and answer.structured_content["is_active"])

    report(
        "end to end: MCP server, 6 confirmed changes, 2 replicas",
        states == [False, True] * 3 and len(questions) == 6,
        f"{len(questions)} questions",
    )


def main() -> None:
    """
    Run the checks that the arguments ask for.
    """
    lines: list[str] = sys.stdin.read().splitlines()

    if sys.argv[1] == "users":
        run(use(sys.argv[2], sys.argv[3], lines[0], lines[1]))
        return

    with ThreadPoolExecutor(32) as pool:
        for name, passed, found in pool.map(check, lines):
            report(name, passed, found)


if __name__ == "__main__":
    main()
