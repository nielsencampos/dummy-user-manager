"""
Pin Tests

The PostgreSQL image is pinned (tag and digest) in several files: compose, the Helm chart's
values, CI's service containers, and the testcontainers of the tests (Python and Go) and the QA.
The MySQL image too. Dependabot bumps only some of them,
so this test fails until every copy says the same thing, and never `latest`.
The Helm chart's version and appVersion follow the app's, and so do the commands in the docs. CI's
uv is the image's, and Go has one version. Every action is a commit, the QA runs on every
combination, and no image is published unless every check passed.
"""

from __future__ import annotations

from json import loads as load_json
from os import environ
from pathlib import Path
from re import MULTILINE, findall, fullmatch
from subprocess import CompletedProcess, run
from tomllib import loads
from typing import Any, Final

from pytest import mark
from yaml import safe_load

from .conftest import MYSQL_IMAGE, POSTGRES_IMAGE

ROOT: Final[Path] = Path(__file__).parents[1]

PINNED_IN: Final[dict[str, tuple[str, ...]]] = {
    POSTGRES_IMAGE: (
        "docker/docker-compose.db-postgresql.yml",
        ".github/workflows/ci.yml",
        "qa/conftest.py",
        "go/internal/dbtest/dbtest.go",
    ),
    MYSQL_IMAGE: (
        "docker/docker-compose.db-mysql.yml",
        ".github/workflows/ci.yml",
        "qa/conftest.py",
        "go/internal/dbtest/dbtest.go",
    ),
}

# Not after an `@`: a host and port such as `user:password@postgres:5432` in a URL is not an image.
IMAGE_PATTERN: Final[str] = (
    r"(?<!@)\b{name}:[\w.\-]+(?:\"\s*\"|\s*)?@sha256:[0-9a-f]{{64}}|(?<!@)\b{name}:[\w.\-]+"
)

# The chart's values split the reference into repository, tag and digest, as charts do.
CHART_VALUES: Final[str] = "charts/dummy-user-manager/values.yaml"
CHART_PATTERN: Final[str] = (
    r"\n(\s+)repository: (postgres|mysql)\n\1tag: ([\w.\-]+)\n\1digest: (sha256:[0-9a-f]{64})\n"
)


def references(text: str, name: str) -> set[str]:
    """
    Return the references to an image in a file, a Python string split over two literals joined
    back.

    Args:
        text (str): The file's content.
        name (str): The image, such as `postgres`.

    Returns:
        set[str]: The references, as `postgres:TAG@sha256:DIGEST` or a bare `postgres:TAG`.
    """
    return {
        "".join(reference.split('"')).replace(" ", "").replace("\n", "")
        for reference in findall(IMAGE_PATTERN.format(name=name), text)
    }


@mark.parametrize("image", PINNED_IN)
def test_same_database_image_everywhere(image: str) -> None:
    """
    Every file pins the same tag and digest as tests/conftest.py.
    """
    assert "latest" not in image
    assert "@sha256:" in image

    for path in PINNED_IN[image]:
        assert references((ROOT / path).read_text(), image.split(":")[0]) == {image}, path


def test_same_database_images_in_the_chart() -> None:
    """
    The chart's values pin the same repository, tag and digest of each database, once.
    """
    pins: list[tuple[str, str, str, str]] = findall(
        CHART_PATTERN, (ROOT / CHART_VALUES).read_text()
    )

    assert [f"{name}:{tag}@{digest}" for _, name, tag, digest in pins] == list(PINNED_IN)


def test_same_uv_in_ci_and_in_the_image() -> None:
    """
    CI installs the uv that the Dockerfile pins (Dependabot bumps only that one), and every
    setup-uv step asks for it: without a version, the action installs the newest release.
    """
    dockerfile: str = (ROOT / "docker/Dockerfile").read_text()
    workflow: str = (ROOT / ".github/workflows/ci.yml").read_text()
    in_image: list[str] = findall(
        r"^FROM ghcr\.io/astral-sh/uv:([\d.]+)@sha256:[0-9a-f]{64} AS uv$", dockerfile, MULTILINE
    )

    assert len(in_image) == 1
    assert findall(r'^  UV_VERSION: "([^"]+)"$', workflow, MULTILINE) == in_image
    assert workflow.count("uses: astral-sh/setup-uv@") == workflow.count(
        "version: ${{ env.UV_VERSION }}"
    )


def test_one_go_version() -> None:
    """
    go/go.mod says the exact Go, patch included, and everything else follows it: every setup-go step
    reads that file, and a `golang` image in any Dockerfile is the same version, pinned by digest.
    Without it, a build could use another Go than the one the tests ran on.
    """
    module: str = (ROOT / "go/go.mod").read_text()
    workflow: str = (ROOT / ".github/workflows/ci.yml").read_text()
    versions: list[str] = findall(r"^go (\d+\.\d+\.\d+)$", module, MULTILINE)

    assert len(versions) == 1
    assert "\ntoolchain " not in module  # it would name a second version
    assert workflow.count("uses: actions/setup-go@") == workflow.count("go-version-file: go/go.mod")
    assert "go-version:" not in workflow

    for dockerfile in (ROOT / "docker").glob("*Dockerfile*"):
        for image in findall(r"^FROM golang:(\S+)", dockerfile.read_text(), MULTILINE):
            assert image.startswith(f"{versions[0]}-"), dockerfile.name
            assert "@sha256:" in image, dockerfile.name


def test_the_images_tried_are_the_ones_published() -> None:
    """
    CI tries the same three images that it publishes: the same Dockerfile, context and target.
    """
    jobs: dict[str, Any] = safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    tried: dict[str, tuple[str, str, str]] = {
        step["with"]["tags"]: (
            step["with"]["context"],
            step["with"]["file"],
            step["with"].get("target", ""),
        )
        for step in jobs["images"]["steps"]
        if "build-push-action" in step.get("uses", "")
    }
    published: dict[str, tuple[str, str, str]] = {
        f"dummy-user-manager{image['suffix']}:ci": (
            image["context"],
            image["file"],
            # `api` is the last stage of docker/Dockerfile, the one a build with no target gives.
            image["target"].removeprefix("api"),
        )
        for image in jobs["build-and-push"]["strategy"]["matrix"]["include"]
    }

    assert tried == published
    assert set(published) == {
        "dummy-user-manager:ci",
        "dummy-user-manager-go:ci",
        "dummy-user-manager-mcp:ci",
    }
    assert findall(
        r"^FROM .* AS (\w+)$", (ROOT / "docker/Dockerfile").read_text(), MULTILINE
    ).pop() == ("api")


def test_chart_follows_the_app_version() -> None:
    """
    The chart's version and appVersion (the default image tag) are the app's version, so a
    release bumps them together and the chart never deploys another version's image.
    """
    app_version: str = loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    chart: str = (ROOT / "charts/dummy-user-manager/Chart.yaml").read_text()

    assert findall(r'^version: "?([^"\s]+)"?$', chart, MULTILINE) == [app_version]
    assert findall(r'^appVersion: "?([^"\s]+)"?$', chart, MULTILINE) == [app_version]


def test_commands_in_the_docs_have_the_app_version() -> None:
    """
    The commands that the docs give to paste install this version: the chart, with
    `--version`, and the images. Not the notes of past releases, nor a tag of somebody's own build.
    """
    version: str = loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    written: dict[str, list[str]] = {
        str(path.relative_to(ROOT)): findall(
            r"(?:--version |dummy-user-manager(?:-go|-mcp)?:)([\d<][^\s`\"]*)",
            path.read_text(),
        )
        for path in [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md")]
        if path.parent.name != "releases" and path.name != "CLAUDE.md"
    }
    wrong: dict[str, list[str]] = {
        path: versions for path, versions in written.items() if set(versions) - {version}
    }

    assert not wrong
    assert sum(map(len, written.values())) >= 30  # ten commands in each language


def test_the_image_needs_every_check() -> None:
    """
    build-and-push waits for the same jobs as ci-ok, the docs checks included (python-versions
    comes with test): a new check job cannot be left out of it.
    """
    workflow: str = (ROOT / ".github/workflows/ci.yml").read_text()
    needs: dict[str, set[str]] = {
        job: set(jobs.split(", "))
        for job, jobs in findall(r"^  ([\w-]+):\n    needs: \[([^\]]+)\]$", workflow, MULTILINE)
    }

    assert needs["build-and-push"] == needs["ci-ok"] - {"python-versions"}

    jobs: set[str] = set(safe_load(workflow)["jobs"])

    # A check job left out of both lists would fail without stopping anything.
    assert jobs - needs["ci-ok"] == {"ci-ok", "build-and-push", "chart-release", "site-release"}


def test_only_a_version_publishes_the_site() -> None:
    """
    The site goes out after the images and the chart of its version, with a tag and nothing else.
    """
    jobs: dict[str, Any] = safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    release: dict[str, Any] = jobs["site-release"]

    assert release["needs"] == ["chart-release"]
    assert release["if"] == jobs["chart-release"]["if"]
    assert "startsWith(github.ref, 'refs/tags/v')" in release["if"]
    assert release["permissions"] == {"pages": "write", "id-token": "write"}
    assert [name for name, job in jobs.items() if "pages" in job.get("permissions", {})] == [
        "site-release"
    ]


def test_a_wrong_tag_publishes_nothing() -> None:
    """
    The tag is compared with the version before the first image is pushed, and the check does fail.
    """
    jobs: dict[str, Any] = safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    steps: list[dict[str, Any]] = jobs["build-and-push"]["steps"]
    names: list[str] = [step.get("name", "") for step in steps]
    check: dict[str, Any] = steps[names.index("Check the version against the tag")]
    version: str = loads((ROOT / "pyproject.toml").read_text())["project"]["version"]

    assert names.index(check["name"]) < names.index("Build and push")
    assert check["if"] == "startsWith(github.ref, 'refs/tags/v')"

    for tag, code in ((f"v{version}", 0), ("v99.0.0", 1)):
        result: CompletedProcess[bytes] = run(
            ["bash", "-ec", check["run"]],
            cwd=ROOT,
            env={**environ, "GITHUB_REF_NAME": tag},
            capture_output=True,
        )

        assert result.returncode == code, tag


def test_ci_runs_every_hook() -> None:
    """
    Every pre-commit hook runs in CI: in a step of its own, or in the one that skips those.
    """
    config: dict[str, Any] = safe_load((ROOT / ".pre-commit-config.yaml").read_text())
    jobs: dict[str, Any] = safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    commands: list[str] = [step.get("run", "") for step in jobs["lint"]["steps"]]
    skipped: list[str] = findall(
        r"^SKIP=(\S+) uv run pre-commit run", "\n".join(commands), MULTILINE
    )
    own: dict[str, str] = {
        "ruff": "uv run ruff check .",
        "ruff-format": "uv run ruff format --check .",
        "codespell": "uv run codespell",
        "pyright": "uv run pyright",
    }

    assert {hook["id"] for repo in config["repos"] for hook in repo["hooks"]} > set(own)
    assert skipped == [",".join(own)]
    assert set(own.values()) <= set(commands)


def test_site_packages_are_exact() -> None:
    """
    The site's packages and its Node are exact versions, as everything else. So is an override,
    which forces a version on the packages of others: css-what 8 has the fix of a security alert,
    and svgo still asks for 7. It leaves when svgo asks for 8 by itself.
    """
    package: dict[str, Any] = load_json((ROOT / "site/package.json").read_text())
    versions: list[str] = [
        package["engines"]["node"],
        *package["dependencies"].values(),
        *package.get("overrides", {}).values(),
    ]

    assert all(fullmatch(r"\d+\.\d+\.\d+", version) for version in versions), versions


def test_actions_are_pinned_by_commit() -> None:
    """
    Every action is a full commit SHA, with its version in a comment: a moved tag changes nothing.
    """
    for workflow in (ROOT / ".github/workflows").glob("*.yml"):
        for line in findall(r"^\s*(?:- )?uses: (.+)$", workflow.read_text(), MULTILINE):
            assert fullmatch(r"[\w./-]+@[0-9a-f]{40} # v\d+\.\d+\.\d+", line), (workflow.name, line)


def test_the_qa_covers_every_combination() -> None:
    """
    CI runs the QA with each API on each database, with and without TLS, and once with both APIs.
    """
    qa: dict[str, Any] = safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]["qa"]
    commands: str = " ".join(step.get("run", "") for step in qa["steps"])

    assert qa["strategy"]["matrix"] == {"api": ["python", "go"], "engine": ["postgresql", "mysql"]}
    assert findall(r"pytest qa (--tls --api|--api) (\S+)", commands) == [
        ("--api", '"$API"'),
        ("--tls --api", '"$API"'),
        ("--api", "both"),
    ]
