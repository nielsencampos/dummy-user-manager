"""
Images QA

Only with `--image`, where every other test already ran on the image of the API, with a read-only
root and no capability. Here: who each container runs as, and the MCP server's image, over stdio and
as a service.
"""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from json import loads
from os import environ
from pathlib import Path
from secrets import token_hex
from typing import Any, Final

from anyio import run
from httpx2 import Client as HttpClient
from httpx2 import Response
from mcp import Client, StdioServerParameters
from playwright.sync_api import APIRequestContext
from pytest import FixtureRequest, fixture

from .conftest import Server, docker_run, free_port, image_of, running
from .report import QaReport

READ_TOOLS: Final[set[str]] = {"whoami", "list_users", "get_user", "user_counts"}
USER: Final[str] = "1000"


@fixture(scope="module")
def personal_token(api: APIRequestContext, server: Server) -> str:
    """
    A `read` personal token of the admin.

    Args:
        api (APIRequestContext): The HTTP client.
        server (Server): The running API.

    Returns:
        str: The token.
    """
    form: dict[str, str | float | bool] = {
        "username": server.admin_email,
        "password": server.admin_password,
    }
    access: str = api.post("/auth/token", form=form).json()["access_token"]

    return api.post(
        "/users/me/tokens",
        headers={"Authorization": f"Bearer {access}"},
        data={"name": "QA of the images"},
    ).json()["token"]


def docker(*arguments: str) -> str:
    """
    Run a docker command.

    Args:
        *arguments (str): Its arguments.

    Returns:
        str: What it printed.
    """
    return subprocess.run(
        ["docker", *arguments], capture_output=True, text=True, check=True
    ).stdout.strip()


def test_not_root(request: FixtureRequest, server: Server, report: QaReport) -> None:
    """
    No image runs as root, by its own default and in the running API.

    Args:
        request (FixtureRequest): pytest's request fixture, for the --image option.
        server (Server): The running API.
        report (QaReport): The QA report.
    """
    report.section("Images")

    for part in ("", "-go", "-mcp"):
        image: str = str(image_of(request.config, part))
        user: str = loads(docker("image", "inspect", image))[0]["Config"]["User"]

        report.check(
            "UI",
            f"The image of {part or 'the API'} is not root",
            200 if user == f"{USER}:{USER}" else 0,
            200,
            user,
        )

    container: str = docker("ps", "-q", "--filter", "label=dum-qa").splitlines()[0]
    rows: list[str] = docker("top", container, "-o", "pid,uid").splitlines()[1:]
    users: set[str] = {row.split()[1] for row in rows}

    report.check("UI", "The running API is not root", 200 if users == {USER} else 0, 200)


def test_mcp_over_stdio(
    request: FixtureRequest, server: Server, personal_token: str, report: QaReport
) -> None:
    """
    An MCP host starts the image, lists its tools and calls one, as in the README.

    Args:
        request (FixtureRequest): pytest's request fixture, for the --image option.
        server (Server): The running API.
        personal_token (str): The token.
        report (QaReport): The QA report.
    """
    command: list[str] = docker_run(
        str(image_of(request.config, "-mcp")), "-i", settings=("DUM_API_URL", "DUM_API_TOKEN")
    )
    parameters: StdioServerParameters = StdioServerParameters(
        command=command[0],
        args=command[1:],
        env={**environ, "DUM_API_URL": server.base_url, "DUM_API_TOKEN": personal_token},
    )

    async def ask() -> tuple[set[str], Any]:
        """
        List the tools and ask who the token is.

        Returns:
            tuple[set[str], Any]: The names of the tools, and the answer.
        """
        async with Client(parameters) as mcp:
            tools: set[str] = {tool.name for tool in (await mcp.list_tools()).tools}

            return tools, (await mcp.call_tool("whoami", {})).structured_content

    # In a thread of its own: Playwright's event loop already runs in this one.
    with ThreadPoolExecutor(1) as pool:
        tools, me = pool.submit(run, ask).result(timeout=60)

    report.check(
        "UI",
        "MCP over stdio: lists its tools",
        200 if tools == READ_TOOLS else 0,
        200,
        f"{len(tools)} tools",
    )
    report.check(
        "UI", "MCP over stdio: whoami", 200 if me["email"] == server.admin_email else 0, 200
    )


def test_mcp_service(
    request: FixtureRequest,
    server: Server,
    personal_token: str,
    tmp_path: Path,
    report: QaReport,
) -> None:
    """
    The same image as a service: up, closed without a token, and open with one.

    Args:
        request (FixtureRequest): pytest's request fixture, for the --image option.
        server (Server): The running API.
        personal_token (str): The token.
        tmp_path (Path): Where the log goes.
        report (QaReport): The QA report.
    """
    port: int = free_port()
    settings: dict[str, str] = {
        "PORT": str(port),
        "ADMIN_EMAIL": server.admin_email,
        "ADMIN_PASSWORD": server.admin_password,
        "DUM_API_URL": server.base_url,
        "DUM_MCP_PORT": str(port),
        "DUM_MCP_STATE_KEY": token_hex(32),
    }
    command: list[str] = docker_run(
        str(image_of(request.config, "-mcp")),
        settings=("DUM_API_URL", "DUM_MCP_PORT", "DUM_MCP_STATE_KEY"),
    )
    call: dict[str, Any] = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "whoami", "arguments": {}},
    }

    with (
        running([*command, "mcp-server-http"], settings, tmp_path / "mcp.log") as service,
        HttpClient(
            base_url=service.base_url,
            headers={"Accept": "application/json, text/event-stream"},
        ) as http,
    ):
        report.check("GET", "MCP service: /health", http.get("/health").status_code, 200)
        report.check("POST", "MCP service: no token", http.post("/mcp", json=call).status_code, 401)

        answer: Response = http.post(
            "/mcp", json=call, headers={"Authorization": f"Bearer {personal_token}"}
        )

        report.check("POST", "MCP service: whoami", answer.status_code, 200)

        assert answer.json()["result"]["structuredContent"]["email"] == server.admin_email

    assert personal_token not in (tmp_path / "mcp.log").read_text()
