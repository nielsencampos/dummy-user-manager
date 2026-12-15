"""
QA Fixtures

Start a throwaway PostgreSQL or MySQL (testcontainers, the pinned image), migrate it with `migrate`,
start the API in a subprocess on it, give the tests Playwright's request context and a browser, and
write the report (HTML and PNG) when the run ends.

Run with `uv run pytest qa`, or `uv run pytest qa --engine mysql`. With `--api go` the API is the Go
one, built from `go/` on the spot: it has only some of the routes so far, so only the flows in
GO_TESTS run. The report goes to `qa/output/report.png` unless `--qa-report` says otherwise.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from os import environ
from pathlib import Path
from secrets import token_hex, token_urlsafe
from typing import IO, Final
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import APIRequestContext, Browser, Error, Playwright, sync_playwright
from pytest import (
    Config,
    FixtureRequest,
    Function,
    Item,
    Parser,
    Session,
    TempPathFactory,
    TestReport,
    fixture,
    mark,
)
from testcontainers.community.mysql import MySqlContainer
from testcontainers.community.postgres import PostgresContainer

from .report import QaReport

QA_REPORT: Final[QaReport] = QaReport()
STARTUP_TIMEOUT_SECONDS: Final[float] = 30.0
# The image of docker/docker-compose.yml, the Helm chart's values.yaml, CI and tests/conftest.py.
POSTGRES_IMAGE: Final[str] = (
    "postgres:19.0-alpine3.25"
    "@sha256:5ff02674c0b20dbb699e58729e56619dec69c9f3f691f303b629c0326f552c89"
)
# The image of CI and tests/conftest.py.
MYSQL_IMAGE: Final[str] = (
    "mysql:9.7.4@sha256:2649e23cc0ddb47550b1d4159662390e43a2326a190ae40365479ef94bded9c0"
)
GO_MODULE: Final[Path] = Path(__file__).parents[1] / "go"
# The flows whose routes the Go API already has. Phase 2b of 4.0.0 brings the others, and then this
# goes away.
GO_TESTS: Final[set[str]] = {
    "test_health",
    "test_login",
    "test_tokens",
    "test_swagger_authorize",
}


@dataclass(frozen=True)
class Server:
    """
    The running API and the admin it was started with.
    """

    base_url: str
    admin_email: str
    admin_password: str


def pytest_addoption(parser: Parser) -> None:
    """
    Add the --qa-report, --engine and --api options.

    Args:
        parser (Parser): pytest's option parser.
    """
    parser.addoption(
        "--qa-report",
        default="qa/output/report.png",
        help="Where to write the QA report screenshot (the HTML goes next to it).",
    )
    parser.addoption(
        "--engine",
        choices=("postgresql", "mysql"),
        default="postgresql",
        help="The database the API runs on.",
    )
    parser.addoption(
        "--api",
        choices=("python", "go"),
        default="python",
        help="The API to test. The Go one is built from go/, which needs Go installed.",
    )


def pytest_collection_modifyitems(config: Config, items: list[Item]) -> None:
    """
    Skip the flows that need a route the Go API does not have yet.

    Args:
        config (Config): pytest's configuration.
        items (list[Item]): The tests collected.
    """
    if config.getoption("--api") != "go":
        return

    for item in items:
        if isinstance(item, Function) and item.name not in GO_TESTS:
            item.add_marker(mark.skip(reason="The Go API does not have these routes yet"))


def pytest_runtest_logreport(report: TestReport) -> None:
    """
    Remember failed tests, so the report footer cannot claim success after one.

    Args:
        report (TestReport): The outcome of one test phase.
    """
    if report.failed:
        QA_REPORT.failed_tests.append(report.nodeid)


def launch_browser(playwright: Playwright) -> Browser:
    """
    Launch Playwright's Chromium, or the installed Google Chrome when that is missing.

    Args:
        playwright (Playwright): The running Playwright instance.

    Returns:
        Browser: A headless browser.
    """
    try:
        return playwright.chromium.launch()
    except Error:
        return playwright.chromium.launch(channel="chrome")


def pytest_sessionfinish(session: Session) -> None:
    """
    Write the report as HTML and as a full-page PNG.

    Args:
        session (Session): The pytest session.
    """
    if not QA_REPORT.sections:
        return

    config: Config = session.config
    png: Path = Path(str(config.getoption("--qa-report")))
    html: Path = png.with_suffix(".html")

    png.parent.mkdir(parents=True, exist_ok=True)
    html.write_text(QA_REPORT.to_html(), encoding="utf-8")

    with sync_playwright() as playwright:
        browser: Browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1512, "height": 900}, device_scale_factor=1)

        page.goto(html.resolve().as_uri())
        page.screenshot(path=str(png), full_page=True)
        browser.close()

    print(f"\nQA report: {png} and {html}")


def free_port() -> int:
    """
    Ask the OS for a free local port.

    Returns:
        int: The port.
    """
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]

    return port


def wait_until_up(base_url: str, process: subprocess.Popen[bytes], log: Path) -> None:
    """
    Wait for /health to answer, or fail with the server log.

    Args:
        base_url (str): The API's URL.
        process (subprocess.Popen[bytes]): The server process.
        log (Path): The server's output, shown if it does not start.

    Raises:
        RuntimeError: If the server exits or does not answer in time.
    """
    deadline: float = time.monotonic() + STARTUP_TIMEOUT_SECONDS

    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError(f"The API exited on startup:\n{log.read_text()}")

        try:
            with urlopen(f"{base_url}/health", timeout=1):
                return
        except (URLError, ConnectionError):
            time.sleep(0.2)

    raise RuntimeError(f"The API did not start in time:\n{log.read_text()}")


@fixture(scope="session")
def database_url(request: FixtureRequest) -> Iterator[str]:
    """
    A throwaway database for the run, migrated by the `migrate` command, as a deploy does.

    Args:
        request (FixtureRequest): pytest's request fixture, for the --engine option.

    Yields:
        str: Its URL.
    """
    engine: str = str(request.config.getoption("--engine"))
    container: MySqlContainer | PostgresContainer = (
        MySqlContainer(MYSQL_IMAGE)
        if engine == "mysql"
        else PostgresContainer(POSTGRES_IMAGE, driver=None)
    )

    QA_REPORT.database = "MySQL" if engine == "mysql" else "PostgreSQL"

    with container:
        url: str = container.get_connection_url()

        subprocess.run(
            [sys.executable, "-m", "dummy_user_manager._scripts.migrate"],
            env={**environ, "DATABASE_URL": url},
            check=True,
        )

        yield url


def api_command(api: str, workdir: Path, port: int) -> list[str]:
    """
    Prepare the API to test.

    Args:
        api (str): `python` or `go`.
        workdir (Path): Where to put the Go binary.
        port (int): The port to listen on. The Go API reads it from PORT.

    Returns:
        list[str]: The command that starts it.
    """
    if api == "python":
        return [sys.executable, "-m", "uvicorn", "dummy_user_manager.main:app", "--port", str(port)]

    binary: Path = workdir / "api"

    subprocess.run(["go", "build", "-o", str(binary), "./cmd/api"], cwd=GO_MODULE, check=True)

    return [str(binary)]


@fixture(scope="session")
def server(
    request: FixtureRequest, tmp_path_factory: TempPathFactory, database_url: str
) -> Iterator[Server]:
    """
    Start the API on a free port, the throwaway database and a random key and admin password.

    Args:
        request (FixtureRequest): pytest's request fixture, for the --api option.
        tmp_path_factory (TempPathFactory): pytest's temporary directories.
        database_url (str): The migrated throwaway database.

    Yields:
        Server: The running API.
    """
    api: str = str(request.config.getoption("--api"))
    workdir: Path = tmp_path_factory.mktemp("qa-server")
    port: int = free_port()
    command: list[str] = api_command(api, workdir, port)
    base_url: str = f"http://127.0.0.1:{port}"
    admin_email: str = "qa.admin@example.com"
    admin_password: str = f"Qa{token_hex(8)}!7"  # random, meets the password rules
    env: dict[str, str] = {
        **environ,
        "DATABASE_URL": database_url,
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "LOGS_PATH": str(workdir / "logs"),
        "LOG_LEVEL": "WARNING",
        "JWT_SECRET_KEY": token_urlsafe(48),
        "ADMIN_NAME": "Quinn Admin",
        "ADMIN_EMAIL": admin_email,
        "ADMIN_PASSWORD": admin_password,
        "MAX_LOGIN_ATTEMPTS": "5",
        "ACCESS_TOKEN_EXPIRE_MINUTES": "15",
        "REFRESH_TOKEN_EXPIRE_DAYS": "7",
        # The QA must not depend on an outside service, and its simple dummy passwords may well
        # be breached; tests/test_breached_passwords.py covers the check on a mocked transport.
        "BREACHED_PASSWORD_CHECK": "off",
    }
    log: Path = workdir / "server.log"
    output: IO[bytes] = log.open("wb")
    process: subprocess.Popen[bytes] = subprocess.Popen(
        command, env=env, stdout=output, stderr=subprocess.STDOUT
    )

    QA_REPORT.api = "Go" if api == "go" else "Python (FastAPI)"

    try:
        wait_until_up(base_url, process, log)

        yield Server(base_url, admin_email, admin_password)
    finally:
        process.terminate()
        process.wait(timeout=10)
        output.close()


@fixture(scope="session")
def playwright() -> Iterator[Playwright]:
    """
    Start Playwright for the session.

    Yields:
        Playwright: The running instance.
    """
    with sync_playwright() as instance:
        yield instance


@fixture(scope="session")
def api(playwright: Playwright, server: Server) -> Iterator[APIRequestContext]:
    """
    An HTTP client bound to the running API.

    Args:
        playwright (Playwright): The running Playwright instance.
        server (Server): The running API.

    Yields:
        APIRequestContext: The client.
    """
    context: APIRequestContext = playwright.request.new_context(base_url=server.base_url)

    QA_REPORT.version = context.get("/openapi.json").json()["info"]["version"]

    yield context

    context.dispose()


@fixture(scope="session")
def browser(playwright: Playwright) -> Iterator[Browser]:
    """
    A headless browser for the Swagger UI flow.

    Args:
        playwright (Playwright): The running Playwright instance.

    Yields:
        Browser: The browser.
    """
    instance: Browser = launch_browser(playwright)

    yield instance

    instance.close()


@fixture(scope="session")
def report() -> QaReport:
    """
    The report the checks are recorded in.

    Returns:
        QaReport: The session's report.
    """
    return QA_REPORT
