"""
Compose Tests

What Docker Compose makes of each choice in `.env`: the 3.x default, the examples in
docker/examples/ and an external database. `docker compose config` only reads the files, so nothing
starts here.
"""

from __future__ import annotations

from json import loads
from os import environ
from pathlib import Path
from subprocess import CompletedProcess, run
from typing import Any, Final

from pytest import mark

ROOT: Final[Path] = Path(__file__).parents[1]
EXAMPLES: Final[list[Path]] = sorted((ROOT / "docker/examples").glob("*.env"))
PASSWORD: Final[str] = "a1b2c3"
IMAGES: Final[dict[str, str]] = {
    "python": "dummy-user-manager:local",
    "go": "dummy-user-manager-go:local",
}


def compose(env_file: Path, *arguments: str) -> CompletedProcess[str]:
    """
    Run `docker compose config` as the README's commands do, with nothing from this shell that could
    choose for it.

    Args:
        env_file (Path): The `.env`.
        *arguments (str): More arguments.

    Returns:
        CompletedProcess[str]: The result.
    """
    return run(
        ["docker", "compose", "--env-file", str(env_file)]
        + ["-f", "docker/docker-compose.yml", "config", "--format", "json", *arguments],
        cwd=ROOT,
        env={name: environ[name] for name in ("PATH", "HOME") if name in environ},
        capture_output=True,
        text=True,
    )


def model(env_file: Path) -> dict[str, Any]:
    """
    Return what Compose would start.

    Args:
        env_file (Path): The `.env`.

    Returns:
        dict[str, Any]: The services and the volumes.
    """
    result: CompletedProcess[str] = compose(env_file)

    assert result.returncode == 0, result.stderr

    return loads(result.stdout)


def test_a_3x_env_file_gives_the_3x_stack(tmp_path: Path) -> None:
    """
    With the `.env` of 3.0.0, which chooses nothing: Python and PostgreSQL, the same services, the
    same volume, the same ports, and no MCP service.
    """
    env_file: Path = tmp_path / ".env"
    env_file.write_text(f"JWT_SECRET_KEY={'k' * 32}\nPOSTGRES_PASSWORD={PASSWORD}\n")

    config: dict[str, Any] = model(env_file)
    services: dict[str, Any] = config["services"]

    assert config["name"] == "docker"
    assert config["volumes"] == {"pgdata": {"name": "docker_pgdata"}}
    assert set(services) == {"api", "migrate", "postgres"}
    assert services["postgres"]["volumes"][0]["source"] == "pgdata"
    assert services["postgres"]["ports"][0]["host_ip"] == "127.0.0.1"
    assert services["api"]["image"] == services["migrate"]["image"] == IMAGES["python"]
    assert services["api"]["ports"][0]["published"] == "8000"
    assert services["api"]["environment"]["DATABASE_URL"] == (
        f"postgresql://dum:{PASSWORD}@postgres:5432/dummy_user_manager"
    )


def test_there_is_an_example_for_each_combination() -> None:
    """
    One example for each API on each database.
    """
    assert [path.stem for path in EXAMPLES] == [
        "go-mysql",
        "go-postgresql",
        "python-mysql",
        "python-postgresql",
    ]


@mark.parametrize("example", EXAMPLES, ids=lambda path: path.stem)
def test_examples(tmp_path: Path, example: Path) -> None:
    """
    An example gives its API on its database, with the migrations from the Python image. It has no
    secret, and Compose asks for the missing password by its name.
    """
    api, database = example.stem.split("-")
    variable: str = "MYSQL_PASSWORD" if database == "mysql" else "POSTGRES_PASSWORD"
    text: str = example.read_text()
    env_file: Path = tmp_path / ".env"

    assert f"\n{variable}=\n" in text
    assert "\nJWT_SECRET_KEY=\n" in text
    assert variable in compose(example).stderr

    env_file.write_text(text.replace(f"{variable}=", f"{variable}={PASSWORD}", 1))

    services: dict[str, Any] = model(env_file)["services"]
    service: str = "mysql" if database == "mysql" else "postgres"
    url: str = services["api"]["environment"]["DATABASE_URL"]

    assert set(services) == {"api", "migrate", service}
    assert services["api"]["image"] == IMAGES[api]
    assert services["migrate"]["image"] == IMAGES["python"]
    assert url.startswith(f"{database}://dum:{PASSWORD}@{service}:")
    assert services["migrate"]["environment"]["DATABASE_URL"] == url
    assert services["migrate"]["depends_on"][service]["condition"] == "service_healthy"


@mark.parametrize("example", EXAMPLES, ids=lambda path: path.stem)
def test_external_database(tmp_path: Path, example: Path) -> None:
    """
    With an external database no database starts, the URL arrives as it was written, and the CA is
    mounted for the API and for the migrations.
    """
    env_file: Path = tmp_path / ".env"
    url: str = "mysql://dum:a$b%40c@db.example.com:3306/users"
    ca: str = str(tmp_path / "ca.pem")
    env_file.write_text(
        f"DUM_API={example.stem.split('-')[0]}\nDUM_DATABASE=external\n"
        f"DATABASE_URL='{url}'\nMYSQL_SSL_CA={ca}\nCOMPOSE_PROFILES=mcp\n"
    )

    services: dict[str, Any] = model(env_file)["services"]

    assert set(services) == {"api", "mcp", "migrate"}

    for name in ("api", "migrate"):
        settings: dict[str, str] = services[name]["environment"]
        mounts: dict[str, str] = {
            mount["target"]: mount["source"] for mount in services[name]["volumes"]
        }

        # Compose writes a dollar as two in what it prints.
        assert settings["DATABASE_URL"].replace("$$", "$") == url
        assert mounts[settings["MYSQL_SSL_CA"]] == ca
        assert settings["PGSSLROOTCERT"] == ""


@mark.parametrize("api", IMAGES)
def test_settings_of_env(tmp_path: Path, api: str) -> None:
    """
    The log level and the breached password check are those of `.env`: who turned the check off
    wants nothing to leave their network. Without them, or empty, they are what they were in 3.x.
    """
    env_file: Path = tmp_path / ".env"
    base: str = f"DUM_API={api}\nPOSTGRES_PASSWORD={PASSWORD}\nCOMPOSE_PROFILES=mcp\n"

    for lines, level, check in (
        ("", "INFO", "enforce"),
        ("LOG_LEVEL=\nBREACHED_PASSWORD_CHECK=\n", "INFO", "enforce"),
        ("LOG_LEVEL=DEBUG\nBREACHED_PASSWORD_CHECK=off\n", "DEBUG", "off"),
    ):
        env_file.write_text(base + lines)

        services: dict[str, Any] = model(env_file)["services"]

        assert services["api"]["environment"]["LOG_LEVEL"] == level
        assert services["mcp"]["environment"]["LOG_LEVEL"] == level
        assert services["api"]["environment"]["BREACHED_PASSWORD_CHECK"] == check


def test_mcp_service_is_private(tmp_path: Path) -> None:
    """
    The MCP service has no token and no password of its own, and only this machine reaches it.
    """
    env_file: Path = tmp_path / ".env"
    env_file.write_text(f"POSTGRES_PASSWORD={PASSWORD}\nCOMPOSE_PROFILES=mcp\n")

    service: dict[str, Any] = model(env_file)["services"]["mcp"]

    assert [port["host_ip"] for port in service["ports"]] == ["127.0.0.1"]
    assert "env_file" not in service
    assert not {"DUM_API_TOKEN", "DATABASE_URL", "JWT_SECRET_KEY"} & set(service["environment"])


def test_a_choice_that_does_not_exist(tmp_path: Path) -> None:
    """
    A wrong name stops Compose, instead of starting something else.
    """
    env_file: Path = tmp_path / ".env"
    env_file.write_text(f"POSTGRES_PASSWORD={PASSWORD}\nDUM_DATABASE=mariadb\n")

    result: CompletedProcess[str] = compose(env_file)

    assert result.returncode != 0
    assert "db-mariadb" in result.stderr
