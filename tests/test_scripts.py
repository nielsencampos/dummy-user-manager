"""
Script Tests

Tests for the CLI entry points in `_scripts/` (serve, clean, seed, create-admin, mcp-server),
called as functions: uvicorn and the MCP stdio loop are replaced, the database ones run against
the test PostgreSQL and the breached password check against the fake range API. `migrate` and
`migrate-from-duckdb` are tested in their own modules.
"""

from __future__ import annotations

from collections.abc import Iterator
from os import environ
from pathlib import Path
from subprocess import CompletedProcess
from sys import stderr
from typing import Any

from bcrypt import checkpw
from httpx2 import MockTransport
from psycopg import Connection
from pytest import CaptureFixture, MonkeyPatch, fixture, mark, raises

from dummy_user_manager._scripts import clean, create_admin, mcp_server, seed, serve
from dummy_user_manager.clients import PwnedPasswordsClient
from dummy_user_manager.mcp_server import McpSettings

from .conftest import ADMIN_PASSWORD, BREACHED_PASSWORD, PwnedRange

UNREACHABLE_URL: str = "postgresql://nobody:s3cret@127.0.0.1:1/none"


def must_not_be_called(*_: Any, **__: Any) -> Any:
    """
    Stand in for something the code under test must not reach.

    Args:
        *_ (Any): Ignored.
        **__ (Any): Ignored.

    Raises:
        AssertionError: Always.
    """
    raise AssertionError("must not be called")


class TestServe:
    """
    Tests for `uv run serve`: the settings it hands to uvicorn.
    """

    @fixture()
    def uvicorn_calls(
        self, monkeypatch: MonkeyPatch
    ) -> list[tuple[tuple[Any, ...], dict[str, Any]]]:
        """
        Replace uvicorn's run with a recorder.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.

        Returns:
            list[tuple[tuple[Any, ...], dict[str, Any]]]: The calls, as (args, kwargs).
        """
        calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

        monkeypatch.setattr(serve, "run", lambda *args, **kwargs: calls.append((args, kwargs)))

        for name in ("HOST", "PORT", "LOG_LEVEL", "RELOAD", "MAX_LOGIN_ATTEMPTS"):
            # Set, then unset: monkeypatch then also undoes what a test's .env puts in os.environ.
            monkeypatch.setenv(name, "")
            monkeypatch.delenv(name)

        return calls

    def test_defaults(
        self,
        uvicorn_calls: list[tuple[tuple[Any, ...], dict[str, Any]]],
        monkeypatch: MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """
        With nothing set, the API listens on 127.0.0.1:8000, info logs, no reload, no .env.

        Args:
            uvicorn_calls (list[tuple[tuple[Any, ...], dict[str, Any]]]): The recorded calls.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            tmp_path (Path): Pytest's per-test temporary directory (no .env in it).
        """
        monkeypatch.chdir(tmp_path)

        serve.main()

        assert uvicorn_calls == [
            (
                ("dummy_user_manager.main:app",),
                {
                    "host": "127.0.0.1",
                    "port": 8000,
                    "log_level": "info",
                    "reload": False,
                },
            )
        ]

    def test_environment_wins_over_env_file(
        self,
        uvicorn_calls: list[tuple[tuple[Any, ...], dict[str, Any]]],
        monkeypatch: MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """
        HOST, PORT, LOG_LEVEL (any case, lowercased for uvicorn) and RELOAD are read, and win
        over a .env in the current directory.

        Args:
            uvicorn_calls (list[tuple[tuple[Any, ...], dict[str, Any]]]): The recorded calls.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            tmp_path (Path): Pytest's per-test temporary directory.
        """
        (tmp_path / ".env").write_text("PORT=1\n")
        monkeypatch.chdir(tmp_path)
        monkeypatch.setenv("HOST", "0.0.0.0")
        monkeypatch.setenv("PORT", "9001")
        monkeypatch.setenv("LOG_LEVEL", " Warning ")
        monkeypatch.setenv("RELOAD", "TRUE")

        serve.main()

        kwargs: dict[str, Any] = uvicorn_calls[0][1]

        assert kwargs["host"] == "0.0.0.0"
        assert kwargs["port"] == 9001
        assert kwargs["log_level"] == "warning"
        assert kwargs["reload"] is True

    def test_env_file(
        self,
        uvicorn_calls: list[tuple[tuple[Any, ...], dict[str, Any]]],
        monkeypatch: MonkeyPatch,
        tmp_path: Path,
    ) -> None:
        """
        The server's own settings are read from a .env too, the app's are in the environment
        before uvicorn starts, and an empty HOST means this machine only, not every interface.

        Args:
            uvicorn_calls (list[tuple[tuple[Any, ...], dict[str, Any]]]): The recorded calls.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            tmp_path (Path): Pytest's per-test temporary directory.
        """
        (tmp_path / ".env").write_text(
            "HOST=\nPORT=9001\nLOG_LEVEL=DEBUG\nRELOAD=true\nMAX_LOGIN_ATTEMPTS=3\n"
        )
        monkeypatch.chdir(tmp_path)

        serve.main()

        assert uvicorn_calls[0][1] == {
            "host": "127.0.0.1",
            "port": 9001,
            "log_level": "debug",
            "reload": True,
        }
        assert environ["MAX_LOGIN_ATTEMPTS"] == "3"

    @mark.parametrize(
        ("variable", "value", "message"),
        [
            ("LOG_LEVEL", "critical", "LOG_LEVEL must be one of"),
            ("PORT", "abc", "PORT must be a positive integer, got 'abc'"),
            ("PORT", "65536", "PORT must be at most 65535"),
        ],
    )
    def test_invalid_settings(
        self,
        uvicorn_calls: list[tuple[tuple[Any, ...], dict[str, Any]]],
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
        variable: str,
        value: str,
        message: str,
    ) -> None:
        """
        An unknown LOG_LEVEL or a PORT that is not a port is one line on stderr and exit 1,
        before uvicorn starts.

        Args:
            uvicorn_calls (list[tuple[tuple[Any, ...], dict[str, Any]]]): The recorded calls.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
            variable (str): The variable to break.
            value (str): Its invalid value.
            message (str): What the error says.
        """
        monkeypatch.setenv(variable, value)

        with raises(SystemExit) as exit_info:
            serve.main()

        assert exit_info.value.code == 1
        assert message in capsys.readouterr().err
        assert uvicorn_calls == []


class TestClean:
    """
    Tests for `uv run clean`, on a temporary tree.
    """

    @fixture()
    def tree(self, tmp_path: Path) -> Path:
        """
        A project-like tree with caches, logs and files that must stay.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.

        Returns:
            Path: The tree's root.
        """
        for directory in ("src/pkg/__pycache__", ".pytest_cache/v", ".ruff_cache/0.1", "logs"):
            (tmp_path / directory).mkdir(parents=True)

        for file in (
            "src/pkg/__pycache__/mod.cpython-313.pyc",
            "src/pkg/stray.pyc",
            "src/pkg/mod.py",
            "logs/20260101.log",
            "logs/20251231.log.zip",
            "pytest_out.txt",
            "README.md",
        ):
            (tmp_path / file).write_text("x")

        return tmp_path

    def test_removes_caches_and_logs_only(
        self, tree: Path, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        Caches, .pyc, logs and their archives go; source files and docs stay. uv and pre-commit
        are run through their CLIs (replaced here).

        Args:
            tree (Path): The temporary tree.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        commands: list[list[str]] = []

        def fake_run(command: list[str], **_: Any) -> CompletedProcess[str]:
            """
            Record the command and succeed.

            Args:
                command (list[str]): The command.
                **_ (Any): The subprocess options.

            Returns:
                CompletedProcess[str]: A success.
            """
            commands.append(command)

            return CompletedProcess(command, 0, "", "")

        monkeypatch.chdir(tree)
        monkeypatch.setattr(clean, "which", lambda name: f"/bin/{name}")
        monkeypatch.setattr(clean, "run", fake_run)

        clean.main()

        remaining: set[str] = {str(p.relative_to(tree)) for p in tree.rglob("*") if p.is_file()}

        assert remaining == {"src/pkg/mod.py", "README.md"}
        assert not (tree / ".pytest_cache").exists()
        assert not (tree / ".ruff_cache").exists()
        assert commands == [["/bin/uv", "cache", "clean"], ["/bin/pre-commit", "clean"]]

        out: str = capsys.readouterr().out

        assert "UV cache cleared" in out
        assert "pre-commit cache cleared" in out
        assert "Cleanup complete" in out

    def test_tools_missing_or_failing(
        self, tmp_path: Path, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        A missing tool or a failing one is reported and does not stop the cleanup.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setattr(clean, "which", lambda name: None)

        clean.clean_uv_cache()
        clean.clean_precommit_cache()

        monkeypatch.setattr(clean, "which", lambda name: f"/bin/{name}")
        monkeypatch.setattr(
            clean, "run", lambda command, **_: CompletedProcess(command, 2, "", " boom \n")
        )

        clean.clean_uv_cache()
        clean.clean_precommit_cache()

        out: str = capsys.readouterr().out

        assert "uv not found in PATH" in out
        assert "pre-commit not found in PATH" in out
        assert out.count("✗ Error: boom") == 2

    def test_remove_path_ignores_a_missing_path(self, tmp_path: Path) -> None:
        """
        A path that is gone already (removed with its parent) is skipped quietly.

        Args:
            tmp_path (Path): Pytest's per-test temporary directory.
        """
        clean.remove_path(tmp_path / "missing")

        assert list(tmp_path.iterdir()) == []


@fixture()
def database_env(monkeypatch: MonkeyPatch, database_url: str, db: Connection[Any]) -> None:
    """
    DATABASE_URL on the test database, and no ADMIN_* or BREACHED_PASSWORD_CHECK set. Depends on
    `db` so the tables are emptied afterwards.

    Args:
        monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        database_url (str): The session's database URL.
        db (Connection[Any]): The test database connection fixture (for its cleanup).
    """
    monkeypatch.setenv("DATABASE_URL", database_url)

    for name in ("ADMIN_NAME", "ADMIN_EMAIL", "ADMIN_PASSWORD", "BREACHED_PASSWORD_CHECK"):
        monkeypatch.delenv(name, raising=False)


class TestSeed:
    """
    Tests for `uv run seed`.
    """

    def test_creates_the_users_then_skips_them(
        self,
        database_env: None,
        db: Connection[Any],
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        The first run creates the 26 users with the user role and working hashes; the second
        skips all of them.

        Args:
            database_env (None): The database environment fixture.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        # A cheap hash: the real one is bcrypt with its default cost, 26 times per run.
        monkeypatch.setattr(seed, "gensalt", lambda: b"$2b$04$abcdefghijklmnopqrstuu")

        seed.main()

        assert "26 user(s) created, 0 skipped" in capsys.readouterr().out
        assert db.execute("SELECT role, COUNT(1) FROM users GROUP BY role").fetchall() == [
            ("user", 26)
        ]

        seed.main()

        assert "0 user(s) created, 26 skipped" in capsys.readouterr().out

    def test_hash_password(self) -> None:
        """
        The seed's hash is a bcrypt hash of the given password.
        """
        hashed: str = seed._hash_password("Alice@1234")

        assert hashed.startswith("$2b$")
        assert checkpw(b"Alice@1234", hashed.encode())

    def test_without_schema(
        self, empty_database_url: str, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        On a database with no schema it exits and says to run migrate.

        Args:
            empty_database_url (str): A new database with no schema.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("DATABASE_URL", empty_database_url)
        monkeypatch.setattr(seed, "gensalt", lambda: b"$2b$04$abcdefghijklmnopqrstuu")

        with raises(SystemExit) as exit_info:
            seed.main()

        assert exit_info.value.code == 1
        assert "run `uv run migrate` first" in capsys.readouterr().err

    @mark.parametrize("url", [None, UNREACHABLE_URL])
    def test_database_errors(
        self, url: str | None, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        Without DATABASE_URL, or with a database that does not answer, it prints one line to
        stderr, never the password, and exits with 1 instead of a traceback.

        Args:
            url (str | None): DATABASE_URL, or None to unset it.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        if url is None:
            monkeypatch.delenv("DATABASE_URL", raising=False)
        else:
            monkeypatch.setenv("DATABASE_URL", url)

        with raises(SystemExit) as exit_info:
            seed.main()

        captured: Any = capsys.readouterr()

        assert exit_info.value.code == 1
        assert captured.out == ""
        assert len(captured.err.strip().splitlines()) == 1
        assert ("DATABASE_URL is not set" if url is None else "Could not connect") in captured.err
        assert "s3cret" not in captured.err


class TestCreateAdmin:
    """
    Tests for `uv run create-admin`.
    """

    @fixture()
    def pwned_range_client(
        self, monkeypatch: MonkeyPatch, pwned_range: PwnedRange
    ) -> Iterator[PwnedRange]:
        """
        Make the script's Pwned Passwords client talk to the fake range API.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            pwned_range (PwnedRange): The fake range API.

        Yields:
            PwnedRange: The fake, to inspect its requests.
        """
        monkeypatch.setattr(
            create_admin,
            "PwnedPasswordsClient",
            lambda: PwnedPasswordsClient(MockTransport(pwned_range)),
        )

        yield pwned_range

    def test_from_environment(
        self,
        database_env: None,
        pwned_range_client: PwnedRange,
        db: Connection[Any],
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        With ADMIN_* set it asks nothing, checks the password and creates an admin.

        Args:
            database_env (None): The database environment fixture.
            pwned_range_client (PwnedRange): The fake range API the script talks to.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
        monkeypatch.setenv("ADMIN_EMAIL", "Admin@Example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)
        monkeypatch.setattr("builtins.input", must_not_be_called)
        monkeypatch.setattr(create_admin, "getpass", must_not_be_called)

        create_admin.main()

        assert "Admin created: Ana Admin <admin@example.com>" in capsys.readouterr().out
        assert db.execute("SELECT email, role FROM users").fetchall() == [
            ("admin@example.com", "admin")
        ]
        assert len(pwned_range_client.requests) == 1

    def test_asks_for_what_is_missing(
        self,
        database_env: None,
        pwned_range_client: PwnedRange,
        db: Connection[Any],
        monkeypatch: MonkeyPatch,
    ) -> None:
        """
        Without ADMIN_* it asks for the name and email with input() and the password with
        getpass(), so the password is not echoed.

        Args:
            database_env (None): The database environment fixture.
            pwned_range_client (PwnedRange): The fake range API the script talks to.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        answers: dict[str, str] = {"Name (first and last): ": "Ana Admin", "Email: ": "a@b.com"}
        secret_prompts: list[str] = []

        def fake_getpass(prompt: str) -> str:
            """
            Record the prompt and type the password.

            Args:
                prompt (str): The prompt.

            Returns:
                str: The password.
            """
            secret_prompts.append(prompt)

            return ADMIN_PASSWORD

        monkeypatch.setattr("builtins.input", lambda prompt: answers.pop(prompt))
        monkeypatch.setattr(create_admin, "getpass", fake_getpass)

        create_admin.main()

        assert answers == {}
        assert secret_prompts == ["Password: "]
        assert db.execute("SELECT email FROM users WHERE role = 'admin'").fetchone() == ("a@b.com",)

    def test_invalid_values(
        self, database_env: None, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        Each invalid field is reported and the script exits before touching the database.

        Args:
            database_env (None): The database environment fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("ADMIN_NAME", "Ana")
        monkeypatch.setenv("ADMIN_EMAIL", "not-an-email")
        monkeypatch.setenv("ADMIN_PASSWORD", "weak")
        monkeypatch.setattr(create_admin, "get_connection", must_not_be_called)

        with raises(SystemExit) as exit_info:
            create_admin.main()

        err: str = capsys.readouterr().err

        assert exit_info.value.code == 1
        assert "✗ name:" in err
        assert "✗ email:" in err
        assert "✗ password:" in err

    def test_bad_breach_check_mode(
        self, database_env: None, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        An unknown BREACHED_PASSWORD_CHECK exits with the allowed values.

        Args:
            database_env (None): The database environment fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
        monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)
        monkeypatch.setenv("BREACHED_PASSWORD_CHECK", "sometimes")

        with raises(SystemExit):
            create_admin.main()

        assert "BREACHED_PASSWORD_CHECK must be one of" in capsys.readouterr().err

    def test_breached_password(
        self,
        database_env: None,
        pwned_range_client: PwnedRange,
        db: Connection[Any],
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        A breached password is refused (enforce is the default) and no admin is created.

        Args:
            database_env (None): The database environment fixture.
            pwned_range_client (PwnedRange): The fake range API the script talks to.
            db (Connection[Any]): The test database connection fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
        monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", BREACHED_PASSWORD)

        with raises(SystemExit):
            create_admin.main()

        assert "data breach" in capsys.readouterr().err
        assert db.execute("SELECT COUNT(1) FROM users").fetchone() == (0,)

    def test_duplicated_email(
        self,
        database_env: None,
        pwned_range_client: PwnedRange,
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        A second admin with the same email exits with the duplicate error.

        Args:
            database_env (None): The database environment fixture.
            pwned_range_client (PwnedRange): The fake range API the script talks to.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
        monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)

        create_admin.main()

        with raises(SystemExit):
            create_admin.main()

        assert "admin@example.com" in capsys.readouterr().err

    def test_without_database_url(
        self, database_env: None, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        Without DATABASE_URL it exits with the configuration error.

        Args:
            database_env (None): The database environment fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.delenv("DATABASE_URL")
        monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
        monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)
        monkeypatch.setenv("BREACHED_PASSWORD_CHECK", "off")

        with raises(SystemExit):
            create_admin.main()

        assert "DATABASE_URL is not set" in capsys.readouterr().err

    def test_without_schema(
        self,
        empty_database_url: str,
        pwned_range_client: PwnedRange,
        monkeypatch: MonkeyPatch,
        capsys: CaptureFixture[str],
    ) -> None:
        """
        On a database with no schema it exits and says to run migrate.

        Args:
            empty_database_url (str): A new database with no schema.
            pwned_range_client (PwnedRange): The fake range API the script talks to.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("DATABASE_URL", empty_database_url)
        monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
        monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)

        with raises(SystemExit):
            create_admin.main()

        assert "run `uv run migrate` first" in capsys.readouterr().err

    def test_unreachable_database(
        self, database_env: None, monkeypatch: MonkeyPatch, capsys: CaptureFixture[str]
    ) -> None:
        """
        A database that does not answer is one line on stderr, without the password, and exit 1.

        Args:
            database_env (None): The database environment fixture.
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
            capsys (CaptureFixture[str]): Pytest's output capture.
        """
        monkeypatch.setenv("DATABASE_URL", UNREACHABLE_URL)
        monkeypatch.setenv("ADMIN_NAME", "Ana Admin")
        monkeypatch.setenv("ADMIN_EMAIL", "admin@example.com")
        monkeypatch.setenv("ADMIN_PASSWORD", ADMIN_PASSWORD)
        monkeypatch.setenv("BREACHED_PASSWORD_CHECK", "off")

        with raises(SystemExit) as exit_info:
            create_admin.main()

        err: str = capsys.readouterr().err

        assert exit_info.value.code == 1
        assert len(err.strip().splitlines()) == 1
        assert "Could not connect to the database" in err
        assert "s3cret" not in err


class TestMcpServerScript:
    """
    Tests for `uv run --extra mcp mcp-server`: settings and the stdio loop's setup and teardown.
    """

    @fixture(autouse=True)
    def restore_logger(self) -> Iterator[None]:
        """
        Put loguru back to its default (one stderr handler) after the script reconfigured it.

        Yields:
            None: Control, during the test.
        """
        yield

        mcp_server.logger.remove()
        mcp_server.logger.add(stderr)

    def test_missing_credentials(self, monkeypatch: MonkeyPatch) -> None:
        """
        Without DUM_API_EMAIL and DUM_API_PASSWORD it exits with an error before serving.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        monkeypatch.delenv("DUM_API_EMAIL", raising=False)
        monkeypatch.delenv("DUM_API_PASSWORD", raising=False)
        monkeypatch.setattr(mcp_server, "run", must_not_be_called)

        with raises(SystemExit) as exit_info:
            mcp_server.main()

        assert exit_info.value.code == 1

    def test_serves_then_closes_the_client(self, monkeypatch: MonkeyPatch) -> None:
        """
        It builds the server on an API client, runs it over stdio and closes the client after,
        even when the loop fails.

        Args:
            monkeypatch (MonkeyPatch): Pytest's monkeypatch fixture.
        """
        events: list[str] = []

        class FakeApi:
            """
            Stands in for ApiClient.
            """

            def __init__(self, settings: McpSettings) -> None:
                """
                Record the settings.

                Args:
                    settings (McpSettings): The settings.
                """
                events.append(f"api {settings.email}")

            async def aclose(self) -> None:
                """
                Record the close.
                """
                events.append("closed")

        class FakeServer:
            """
            Stands in for the FastMCP server.
            """

            async def run_stdio_async(self) -> None:
                """
                Record the run and fail, as a broken pipe would.

                Raises:
                    RuntimeError: Always.
                """
                events.append("serving")

                raise RuntimeError("stdin closed")

        monkeypatch.setenv("DUM_API_EMAIL", "mcp@example.com")
        monkeypatch.setenv("DUM_API_PASSWORD", "x")
        monkeypatch.delenv("DUM_API_URL", raising=False)
        monkeypatch.setattr(mcp_server, "ApiClient", FakeApi)
        monkeypatch.setattr(mcp_server, "build_server", lambda api: FakeServer())

        with raises(RuntimeError, match="stdin closed"):
            mcp_server.main()

        assert events == ["api mcp@example.com", "serving", "closed"]
