"""
TLS QA

Only with `--tls`, where every other test already ran through a connection whose certificate was
checked. Here the same API does not start when the certificate is of another CA or for another
name, and what it prints gives no secret away.
"""

from __future__ import annotations

import subprocess
from concurrent.futures import ThreadPoolExecutor
from os import environ
from pathlib import Path
from typing import Final

from pytest import Config, FixtureRequest
from tests.tls import checked_by

from .conftest import DatabaseServer, api_command, api_settings, free_port
from .report import QaReport

# An API gives the database 30 seconds to appear before it gives up.
GIVES_UP_SECONDS: Final[int] = 60


def test_wrong_certificate(
    request: FixtureRequest,
    pytestconfig: Config,
    database: DatabaseServer,
    tmp_path: Path,
    report: QaReport,
) -> None:
    """
    Start the API with the wrong CA, and with a name that is not in the certificate, both at once.

    Args:
        request (FixtureRequest): pytest's request fixture.
        pytestconfig (Config): pytest's configuration, for the --api and --engine options.
        database (DatabaseServer): The database, which only takes TLS.
        tmp_path (Path): Where the logs go.
        report (QaReport): The QA report.
    """
    report.section("TLS to the database")

    engine: str = str(pytestconfig.getoption("--engine"))
    trusted: Path = database.certificates / "ca.pem"
    stranger: Path = database.certificates / "other.pem"
    by_address: str = database.url.replace("@localhost:", "@127.0.0.1:")
    cases: dict[str, dict[str, str]] = {
        "The API does not start with the wrong CA": checked_by(engine, stranger),
        "The API does not start when the certificate is for another name": {
            **checked_by(engine, trusted),
            "DATABASE_URL": by_address,
        },
    }

    assert by_address != database.url

    starts: list[tuple[list[str], dict[str, str]]] = []

    for wrong in cases.values():
        port: int = free_port()
        command: list[str] = api_command(str(pytestconfig.getoption("--api")), request)
        starts.append((command, {**api_settings(database, port, tmp_path / str(port)), **wrong}))

    def start(prepared: tuple[list[str], dict[str, str]]) -> tuple[int, str]:
        """
        Start the API and wait until it gives up.

        Args:
            prepared (tuple[list[str], dict[str, str]]): The command and the settings.

        Returns:
            tuple[int, str]: Its exit code, and what it printed.
        """
        ended: subprocess.CompletedProcess[str] = subprocess.run(
            prepared[0],
            env={**environ, **prepared[1]},
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=GIVES_UP_SECONDS,
        )

        return ended.returncode, ended.stdout

    with ThreadPoolExecutor(len(starts)) as pool:
        ends: list[tuple[int, str]] = list(pool.map(start, starts))

    password: str = database.url.split(":")[2].split("@")[0]

    for label, (_, settings), (code, output) in zip(cases, starts, ends, strict=True):
        secrets: list[str] = [password, settings["JWT_SECRET_KEY"], settings["ADMIN_PASSWORD"]]

        report.check("UI", label, 200 if code != 0 else 0, 200, f"exit code {code}")
        report.check(
            "UI",
            "It says why, and gives no secret away",
            200
            if "certificate" in output.lower() and not any(secret in output for secret in secrets)
            else 0,
            200,
        )
