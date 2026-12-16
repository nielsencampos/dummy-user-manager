"""
Switch Database Tests

scripts/switch_database.sh with a `docker` that only pretends, so each of its calls can fail, or be
interrupted, in a moment. Whatever happens, `.env` and the API end on the same database, and it is
the old one unless the move was complete or the new one already has changes of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from os import environ, getpid, readlink
from pathlib import Path
from shutil import copy, which
from subprocess import CompletedProcess, run
from typing import Final

from pytest import fixture, mark

SCRIPT: Final[Path] = Path(__file__).parents[1] / "scripts/switch_database.sh"
OLD_PASSWORD: Final[str] = "0ldpassw0rd"
NEW_PASSWORD: Final[str] = "n3wpassw0rd"
OLD_URL: Final[str] = (
    "DATABASE_URL=postgresql://dum:${POSTGRES_PASSWORD}@127.0.0.1:5432/dummy_user_manager\n"
)
# As a 3.x one: the URL comes before the password of the new database.
OLD_ENV: Final[str] = (
    f"# mine\nJWT_SECRET_KEY=k\nPOSTGRES_PASSWORD={OLD_PASSWORD}\n{OLD_URL}"
    f"MYSQL_PASSWORD={NEW_PASSWORD}\n"
)
# Up to the question, then up to the end of the move.
CHECKS: Final[range] = range(1, 10)
MOVE: Final[range] = range(10, 14)

# It writes down each call, and which database .env chose when the API was started. FAULT is the
# number of the call that goes wrong, and KIND how: an error, or a signal to the script.
DOCKER: Final[str] = r"""#!/usr/bin/env bash
echo "$*" >>calls
call=$(grep -c "^compose\|^ps\|^inspect\|^stop" calls)
if [ "$call" = "${FAULT-}" ]; then
  [ "$KIND" = error ] && exit 1
  kill "-$KIND" "$(cat pid)"
fi
case "$*" in
*Config.Labels*) echo project ;;
*Config.Env*) echo "DATABASE_URL=postgresql://dum:$OLD@postgres:5432/dummy_user_manager" ;;
*"ps -q api") echo container ;;
*"stop -t 30 api") echo stopped >api ;;
*" up -d "*api) grep -q "^DUM_DATABASE=" .env && echo new >api || echo old >api ;;
*"--env-file .env "*"migrate-db --check") [ ! -e written ] ;;
*"migrate-db --check") echo "  ✓ Users: 27 to copy." ;;
esac
"""


@dataclass(frozen=True)
class Install:
    """
    A pretended install: a directory with the script, a `.env` and the `docker` that pretends.
    """

    root: Path

    def switch(
        self, *arguments: str, answer: str = "y\n", **variables: str
    ) -> CompletedProcess[str]:
        """
        Run the script.

        Args:
            *arguments (str): Its arguments.
            answer (str): What the person types.
            **variables (str): What the pretended `docker` reads.

        Returns:
            CompletedProcess[str]: The result.
        """
        return run(
            [
                "bash",
                "-c",
                'echo $$ >pid; exec bash scripts/switch_database.sh "$@"',
                "-",
                *arguments,
            ],
            cwd=self.root,
            env={
                **environ,
                "PATH": f"{self.root / 'bin'}:{environ['PATH']}",
                "OLD": OLD_PASSWORD,
                **variables,
            },
            input=answer,
            capture_output=True,
            text=True,
            timeout=30,
            start_new_session=True,
        )

    @property
    def api(self) -> str:
        """
        What the API was last told.

        Returns:
            str: `old` or `new`, the database it was started on, or `stopped`.
        """
        return (self.root / "api").read_text().strip()

    @property
    def env(self) -> str:
        """
        The `.env`.

        Returns:
            str: Its text.
        """
        return (self.root / ".env").read_text()

    @property
    def calls(self) -> str:
        """
        Every call to `docker`.

        Returns:
            str: One per line, with its arguments.
        """
        return (self.root / "calls").read_text()

    def leftovers(self) -> list[str]:
        """
        List the copies of `.env` that are still there.

        Returns:
            list[str]: Their names.
        """
        return sorted(path.name for path in self.root.glob(".env.*"))


@fixture()
def install(tmp_path: Path) -> Install:
    """
    An install whose API runs on PostgreSQL.

    Args:
        tmp_path (Path): pytest's temporary directory.

    Returns:
        Install: The install.
    """
    (tmp_path / "scripts").mkdir()
    (tmp_path / "bin").mkdir()
    copy(SCRIPT, tmp_path / "scripts")
    (tmp_path / "bin/docker").write_text(DOCKER)
    (tmp_path / "bin/docker").chmod(0o755)
    (tmp_path / ".env").write_text(OLD_ENV)
    (tmp_path / ".env").chmod(0o640)
    (tmp_path / "api").write_text("old")

    return Install(tmp_path)


def test_to_a_local_database(install: Install) -> None:
    """
    The whole move: `.env` points to the new database, with the URL after the password that it uses,
    and keeps the rest and its permissions. No password is in an argument nor in the output.
    """
    result: CompletedProcess[str] = install.switch("local")

    assert result.returncode == 0, result.stderr
    assert install.api == "new"
    assert install.env == OLD_ENV.replace(OLD_URL, "") + (
        "DUM_DATABASE=mysql\n"
        "DATABASE_URL=mysql://dum:${MYSQL_PASSWORD}@127.0.0.1:3306/dummy_user_manager\n"
    )
    assert (install.root / ".env").stat().st_mode & 0o777 == 0o640
    assert install.leftovers() == []

    for password in (OLD_PASSWORD, NEW_PASSWORD):
        assert password not in install.calls + result.stdout + result.stderr


def test_makes_the_missing_password(install: Install) -> None:
    """
    With no password for the new database, one is made, and it stays in `.env` even when the answer
    is no: the volume of the database was created with it.
    """
    (install.root / ".env").write_text("POSTGRES_PASSWORD=x\n")

    assert install.switch("local", answer="n\n").returncode == 1

    lines: list[str] = install.env.splitlines()

    assert lines[0] == "POSTGRES_PASSWORD=x"
    assert lines[1].startswith("MYSQL_PASSWORD=")
    assert len(lines[1].split("=")[1]) == 48
    assert len(lines) == 2
    assert "stop -t 30 api" not in install.calls


@mark.parametrize("by_file", [True, False])
def test_to_an_external_database(install: Install, by_file: bool) -> None:
    """
    The URL is typed or comes from a file. It goes to `.env` as it is, and is shown nowhere.
    """
    url: str = "mysql://dum:s3cret$HOME%40@db.example.com:3306/users"
    (install.root / "url").write_text(url)

    result: CompletedProcess[str] = (
        install.switch("external", "--url-file", "url")
        if by_file
        else install.switch("external", answer=f"{url}\ny\n")
    )

    assert result.returncode == 0, result.stderr
    assert install.env == (
        OLD_ENV.replace(OLD_URL, f"DATABASE_URL='{url}'\n") + "DUM_DATABASE=external\n"
    )
    assert "s3cret" not in install.calls + result.stdout + result.stderr


@mark.parametrize(
    "url", ["postgresql://dum:s3cret@h/db", "mysql://dum:s3'cret@h/db", "http://s3cret", ""]
)
def test_a_wrong_url(install: Install, url: str) -> None:
    """
    A URL that cannot work stops everything, with nothing changed and nothing quoted.
    """
    result: CompletedProcess[str] = install.switch("external", answer=f"{url}\ny\n")

    assert result.returncode == 1
    assert "s3cret" not in result.stdout + result.stderr
    assert (install.env, install.api, install.leftovers()) == (OLD_ENV, "old", [])


@mark.parametrize("kind", ["error", "INT", "TERM", "HUP"])
@mark.parametrize("call", [*CHECKS, *MOVE])
def test_any_failure_goes_back(install: Install, call: int, kind: str) -> None:
    """
    Each call to docker fails, or the script is interrupted during it: `.env` is what it was, and
    the API runs on the old database.
    """
    result: CompletedProcess[str] = install.switch("local", FAULT=str(call), KIND=kind)

    assert result.returncode == 1, result.stdout
    assert (install.env, install.api, install.leftovers()) == (OLD_ENV, "old", [])
    assert ("stop -t 30 api" in install.calls) == (call in MOVE)


def test_what_was_written_to_the_new_database_is_kept(install: Install) -> None:
    """
    A failure after somebody used the API on the new database: going back would lose what they
    wrote.
    """
    (install.root / "written").touch()

    result: CompletedProcess[str] = install.switch("local", FAULT=str(MOVE[-1]), KIND="error")

    assert result.returncode == 0
    assert "already has changes of its own" in result.stderr
    assert "DUM_DATABASE=mysql" in install.env
    assert (install.api, install.leftovers()) == ("new", [])


def test_interrupted_just_before_env_changes(install: Install) -> None:
    """
    An interruption between the copy and the new `.env`: the old one is still there, so it goes back
    without taking the old database for the new one.
    """
    (install.root / "written").touch()  # what a look at the old database would say
    (install.root / "bin/mv").write_text(
        '#!/bin/sh\n[ "$2" != .env.switch ] || { kill -TERM "$(cat pid)"; exit 1; }\n'
        f'exec {which("mv")} "$@"\n'
    )
    (install.root / "bin/mv").chmod(0o755)

    assert install.switch("local").returncode == 1
    assert (install.env, install.api, install.leftovers()) == (OLD_ENV, "old", [])


def test_one_run_at_a_time(install: Install) -> None:
    """
    A second run stops at once, and leaves the files of the first one alone: it used to delete them,
    and the first one then said that the move was complete, with the database in use stopped.
    """
    lock: Path = install.root / ".env.switch.pid"
    lock.symlink_to(str(getpid()))
    (install.root / ".env.switch").write_text("of the first run")

    result: CompletedProcess[str] = install.switch("local")

    assert result.returncode == 1
    assert f"Another run is in progress: process {getpid()}" in result.stderr
    assert readlink(lock) == str(getpid())
    assert (install.root / ".env.switch").read_text() == "of the first run"
    assert not (install.root / "calls").exists()


def test_the_lock_of_a_run_that_ended(install: Install) -> None:
    """
    After a reboot the lock names a process that is gone: the next run takes it over.
    """
    (install.root / ".env.switch.pid").symlink_to("999999999")

    assert install.switch("local").returncode == 0
    assert (install.api, install.leftovers()) == ("new", [])


def test_the_new_env_is_lost(install: Install) -> None:
    """
    Somebody deletes the new `.env` before it takes its place: the API goes back to the old
    database, instead of the script saying that it runs on the new one.
    """
    (install.root / "written").touch()  # what a look at the old database would say
    (install.root / "bin/mv").write_text(
        f'#!/bin/sh\n[ "$2" != .env.switch ] || rm -f .env.switch\nexec {which("mv")} "$@"\n'
    )
    (install.root / "bin/mv").chmod(0o755)

    result: CompletedProcess[str] = install.switch("local")

    assert result.returncode == 1
    assert "is running on MySQL" not in result.stdout
    assert (install.env, install.api, install.leftovers()) == (OLD_ENV, "old", [])


def test_a_new_database_that_does_not_work(install: Install) -> None:
    """
    When the new database does not let anybody in, the message has both reasons, the password and a
    first start that was interrupted, and the command that deletes the volume.
    """
    migrate: int = 7

    result: CompletedProcess[str] = install.switch("local", FAULT=str(migrate), KIND="error")

    assert "must be the password it was made with" in result.stderr
    assert "first start was interrupted" in result.stderr
    assert "docker volume rm project_mysqldata" in result.stderr


@mark.parametrize(
    ("line", "is_kept"),
    [
        (f"MYSQL_PASSWORD = {NEW_PASSWORD}", True),
        (f"MYSQL_PASSWORD={NEW_PASSWORD} # mine", True),
        ("MYSQL_PASSWORD=#x", True),
        ("MYSQL_PASSWORD=", False),
        ("MYSQL_PASSWORD= # not yet", False),
    ],
)
def test_a_password_is_never_replaced(install: Install, line: str, is_kept: bool) -> None:
    """
    A password is kept however Compose lets it be written, and only a missing one is made.
    """
    (install.root / ".env").write_text(f"POSTGRES_PASSWORD=x\n{line}\n")

    install.switch("local", answer="n\n")

    assert (line in install.env.splitlines()) == is_kept


def test_a_run_that_was_cut(install: Install) -> None:
    """
    After a reboot in the middle of a move, the copy of `.env` is not overwritten: the script says
    how to go back, and does nothing.
    """
    (install.root / ".env.before-switch").write_text("the real one")

    result: CompletedProcess[str] = install.switch("local")

    assert result.returncode == 1
    assert "mv .env.before-switch .env" in result.stderr
    assert (install.root / ".env.before-switch").read_text() == "the real one"
    assert not (install.root / "calls").exists()
