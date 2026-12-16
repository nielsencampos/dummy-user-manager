"""
QA Fixtures

Start a throwaway PostgreSQL or MySQL (testcontainers, the pinned image), migrate it with `migrate`,
start the API in a subprocess on it, give the tests Playwright's request context and a browser, and
write the report (HTML and PNG) when the run ends.

Run with `uv run pytest qa`, or `uv run pytest qa --engine mysql`. With `--api go` the API is the Go
one, built from `go/` on the spot. With `--tls` the database only takes TLS, with a certificate of a
test CA, and the API checks it. `--api both` is another suite: both APIs at once on one database
(test_both_qa.py), and no other test. With `--image` the API, the migrations and the MCP server run
from their images, as a deploy runs them. With `--url` the API already runs somewhere, such as a
cluster: nothing is started, and its first admin is in QA_ADMIN_EMAIL and QA_ADMIN_PASSWORD. It must
be a throwaway one, with MAX_LOGIN_ATTEMPTS=5 and BREACHED_PASSWORD_CHECK=off. The report goes to `qa/output/report.png` unless
`--qa-report` says otherwise.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from os import environ
from pathlib import Path
from secrets import token_hex, token_urlsafe
from typing import Final
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import APIRequestContext, Browser, Error, Playwright, sync_playwright
from pytest import (
    Config,
    FixtureRequest,
    Item,
    Parser,
    Session,
    TempPathFactory,
    TestReport,
    fixture,
)
from testcontainers.community.mysql import MySqlContainer
from testcontainers.community.postgres import PostgresContainer
from tests.tls import checked_by, issue_certificates, require_tls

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
# What a container takes from the environment of `docker run`. The names only: a value in an
# argument would be seen by everyone on the machine.
CONTAINER_SETTINGS: Final[tuple[str, ...]] = (
    *("DATABASE_URL", "PGSSLMODE", "PGSSLROOTCERT", "MYSQL_SSL_CA", "JWT_SECRET_KEY"),
    *("HOST", "PORT", "LOG_LEVEL", "ADMIN_NAME", "ADMIN_EMAIL", "ADMIN_PASSWORD"),
    *("MAX_LOGIN_ATTEMPTS", "ACCESS_TOKEN_EXPIRE_MINUTES", "REFRESH_TOKEN_EXPIRE_DAYS"),
    "BREACHED_PASSWORD_CHECK",
)
GO_MODULE: Final[Path] = Path(__file__).parents[1] / "go"


@dataclass(frozen=True)
class Server:
    """
    The running API and the admin it was started with.
    """

    base_url: str
    admin_email: str
    admin_password: str


@dataclass(frozen=True)
class DatabaseServer:
    """
    The throwaway database, as an API gets it.
    """

    url: str
    root_url: str  # the same, as a user who may create a trigger
    settings: dict[str, str]  # DATABASE_URL, and what checks the server's certificate with --tls
    certificates: Path


def pytest_addoption(parser: Parser) -> None:
    """
    Add the --qa-report, --engine, --api and --tls options.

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
        choices=("python", "go", "both"),
        default="python",
        help="The API to test. The Go one is built from go/, which needs Go installed. `both` only "
        "runs the tests with the two on one database.",
    )
    parser.addoption(
        "--tls",
        action="store_true",
        help="Reach the database through TLS only, with its certificate and name checked.",
    )
    parser.addoption(
        "--image",
        help="Run the images instead of the source: the name and tag of the Python one, such as "
        "dummy-user-manager:local. The others have the same tag, and -go and -mcp after the name.",
    )
    parser.addoption(
        "--url",
        help="Test an API that already runs, at this URL, instead of starting one. --api and --engine "
        "then only say what it is, in the report.",
    )


def pytest_collection_modifyitems(config: Config, items: list[Item]) -> None:
    """
    Keep the tests of the chosen suite: the ones with both APIs are for `--api both`, the ones about
    TLS for `--tls`, and the ones about the images for `--image`.

    Args:
        config (Config): pytest's configuration.
        items (list[Item]): The collected tests, changed in place.
    """
    both: bool = config.getoption("--api") == "both"
    tls: bool = bool(config.getoption("--tls"))
    image: bool = bool(config.getoption("--image"))

    items[:] = [
        item
        for item in items
        if (item.path.name == "test_both_qa.py") == both
        and (tls or item.path.name != "test_tls_qa.py")
        and (image or item.path.name != "test_image_qa.py")
    ]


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


def image_of(config: Config, part: str = "") -> str | None:
    """
    Name an image of the run.

    Args:
        config (Config): pytest's configuration, for the --image option.
        part (str): `-go` or `-mcp`; empty for the Python API.

    Returns:
        str | None: The image, or None when the run uses the source.
    """
    image: str | None = config.getoption("--image")

    if image is None:
        return None

    name, tag = image.rsplit(":", 1)

    return f"{name}{part}:{tag}"


def docker_run(image: str, *options: str, settings: tuple[str, ...]) -> list[str]:
    """
    Give the start of the command that runs an image, as restricted as a deploy may be: nothing to
    write on but /tmp. It uses this machine's network, where the database is at `localhost`.

    Args:
        image (str): The image.
        *options (str): More options of `docker run`.
        settings (tuple[str, ...]): The environment variables it takes from this process.

    Returns:
        list[str]: The command. The container's own goes after it.
    """
    variables: list[str] = [argument for name in settings for argument in ("-e", name)]
    sandbox: list[str] = ["--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL"]

    return [
        *("docker", "run", "--rm", "--label", "dum-qa", "--network", "host", *sandbox),
        *(*variables, *options, image),
    ]


def api_image(config: Config, api: str, certificates: Path) -> list[str] | None:
    """
    Give the command that runs the image of an API.

    Args:
        config (Config): pytest's configuration, for the --image option.
        api (str): `python` or `go`.
        certificates (Path): Where the CAs are, for --tls.

    Returns:
        list[str] | None: The command, or None when the run uses the source.
    """
    image: str | None = image_of(config, "-go" if api == "go" else "")

    if image is None:
        return None

    return docker_run(
        image,
        *("-e", "LOGS_PATH=/tmp/logs", "-v", f"{certificates}:{certificates}:ro"),
        settings=CONTAINER_SETTINGS,
    )


@fixture(scope="session")
def database(
    request: FixtureRequest, tmp_path_factory: TempPathFactory
) -> Iterator[DatabaseServer]:
    """
    A throwaway database for the run, migrated by the `migrate` command, as a deploy does.

    Args:
        request (FixtureRequest): pytest's request fixture, for the --engine and --tls options.
        tmp_path_factory (TempPathFactory): pytest's temporary directories.

    Yields:
        DatabaseServer: The database.
    """
    engine: str = str(request.config.getoption("--engine"))
    tls: bool = bool(request.config.getoption("--tls"))
    certificates: Path = tmp_path_factory.mktemp("qa-tls")
    password: str = token_hex(16)  # its own, to look for it in what the API prints
    container: MySqlContainer | PostgresContainer = (
        MySqlContainer(MYSQL_IMAGE, password=password, root_password=password)
        if engine == "mysql"
        else PostgresContainer(POSTGRES_IMAGE, password=password, driver=None)
    )

    QA_REPORT.database = "MySQL" if engine == "mysql" else "PostgreSQL"

    if tls:
        QA_REPORT.database += " over TLS"
        issue_certificates(certificates)
        require_tls(container, certificates)

    with container:
        url: str = container.get_connection_url()
        settings: dict[str, str] = {"DATABASE_URL": url}

        if tls:
            settings |= checked_by(engine, certificates / "ca.pem")

        image: list[str] | None = api_image(request.config, "python", certificates)

        subprocess.run(
            [*image, "migrate"]
            if image
            else [sys.executable, "-m", "dummy_user_manager._scripts.migrate"],
            env={**environ, **settings},
            check=True,
        )

        root_url: str = url.replace("//test:", "//root:") if engine == "mysql" else url

        yield DatabaseServer(url, root_url, settings, certificates)


@fixture(scope="session")
def go_api(tmp_path_factory: TempPathFactory) -> Path:
    """
    The Go API, built from go/.

    Args:
        tmp_path_factory (TempPathFactory): pytest's temporary directories.

    Returns:
        Path: The binary.
    """
    binary: Path = tmp_path_factory.mktemp("qa-go") / "api"

    subprocess.run(["go", "build", "-o", str(binary), "./cmd/api"], cwd=GO_MODULE, check=True)

    return binary


def api_command(api: str, request: FixtureRequest) -> list[str]:
    """
    Give the command that starts an API, as a deploy does. Everything else is in its settings.

    Args:
        api (str): `python` or `go`.
        request (FixtureRequest): pytest's request fixture, to build the Go API only when asked.

    Returns:
        list[str]: The command.
    """
    database: DatabaseServer = request.getfixturevalue("database")
    image: list[str] | None = api_image(request.config, api, database.certificates)

    if image:
        return image

    if api == "go":
        return [str(request.getfixturevalue("go_api"))]

    return [sys.executable, "-m", "dummy_user_manager._scripts.serve"]


def api_settings(database: DatabaseServer, port: int, logs: Path) -> dict[str, str]:
    """
    Build the settings of an API, with a new random key and admin password.

    Args:
        database (DatabaseServer): The migrated throwaway database.
        port (int): The port to listen on.
        logs (Path): Where the Python API writes its log files.

    Returns:
        dict[str, str]: The environment variables.
    """
    return {
        **database.settings,
        "HOST": "127.0.0.1",
        "PORT": str(port),
        "LOGS_PATH": str(logs),
        "LOG_LEVEL": "WARNING",
        "JWT_SECRET_KEY": token_urlsafe(48),
        "ADMIN_NAME": "Quinn Admin",
        "ADMIN_EMAIL": "qa.admin@example.com",
        "ADMIN_PASSWORD": f"Qa{token_hex(8)}!7",  # random, meets the password rules
        "MAX_LOGIN_ATTEMPTS": "5",
        "ACCESS_TOKEN_EXPIRE_MINUTES": "15",
        "REFRESH_TOKEN_EXPIRE_DAYS": "7",
        # The QA must not depend on an outside service, and its simple dummy passwords may well
        # be breached; tests/test_breached_passwords.py covers the check on a mocked transport.
        "BREACHED_PASSWORD_CHECK": "off",
    }


@contextmanager
def running(command: list[str], settings: dict[str, str], log: Path) -> Iterator[Server]:
    """
    Run an API until the end of the block.

    Args:
        command (list[str]): The command that starts it.
        settings (dict[str, str]): Its environment variables, on top of this process's.
        log (Path): Where its output goes.

    Yields:
        Server: The running API.
    """
    base_url: str = f"http://127.0.0.1:{settings['PORT']}"

    with log.open("wb") as output:
        process: subprocess.Popen[bytes] = subprocess.Popen(
            command,
            env={**environ, **settings},
            cwd=log.parent,  # `serve` reads a .env where it starts: not the developer's
            stdout=output,
            stderr=subprocess.STDOUT,
        )

        try:
            wait_until_up(base_url, process, log)

            yield Server(base_url, settings["ADMIN_EMAIL"], settings["ADMIN_PASSWORD"])
        finally:
            process.terminate()
            process.wait(timeout=30)


@fixture(scope="session")
def server(request: FixtureRequest, tmp_path_factory: TempPathFactory) -> Iterator[Server]:
    """
    Start the API on a free port, the throwaway database and a random key and admin password. Or
    find the one that already runs, with --url.

    Args:
        request (FixtureRequest): pytest's request fixture, for the --api option.
        tmp_path_factory (TempPathFactory): pytest's temporary directories.

    Yields:
        Server: The running API.
    """
    api: str = str(request.config.getoption("--api"))
    url: str | None = request.config.getoption("--url")

    QA_REPORT.api = "Go" if api == "go" else "Python (FastAPI)"

    if url:
        QA_REPORT.api += f", at {url}"
        QA_REPORT.database = (
            "MySQL" if request.config.getoption("--engine") == "mysql" else "PostgreSQL"
        )

        yield Server(url, environ["QA_ADMIN_EMAIL"], environ["QA_ADMIN_PASSWORD"])
        return

    database: DatabaseServer = request.getfixturevalue("database")
    workdir: Path = tmp_path_factory.mktemp("qa-server")
    port: int = free_port()
    settings: dict[str, str] = api_settings(database, port, workdir / "logs")

    if request.config.getoption("--image"):
        QA_REPORT.api += ", from its image"

    with running(api_command(api, request), settings, workdir / "server.log") as running_api:
        yield running_api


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
