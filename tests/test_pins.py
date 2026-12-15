"""
Pin Tests

The PostgreSQL image is pinned (tag and digest) in several files: compose, Kubernetes, CI's
service container, and the testcontainers of the tests and the QA. Dependabot bumps only some of
them, so this test fails until every copy says the same thing, and never `latest`.
"""

from __future__ import annotations

from pathlib import Path
from re import findall
from typing import Final

from .conftest import POSTGRES_IMAGE

ROOT: Final[Path] = Path(__file__).parents[1]

PINNED_IN: Final[tuple[str, ...]] = (
    "docker/docker-compose.yml",
    "k8s/postgres.yaml",
    ".github/workflows/ci.yml",
    "qa/conftest.py",
)

# Not after an `@`: a host and port such as `user:password@postgres:5432` in a URL is not an image.
IMAGE_PATTERN: Final[str] = (
    r"(?<!@)postgres:[\w.\-]+(?:\"\s*\"|\s*)?@sha256:[0-9a-f]{64}|(?<!@)postgres:[\w.\-]+"
)


def references(text: str) -> set[str]:
    """
    Return the postgres image references in a file, a Python string split over two literals
    joined back.

    Args:
        text (str): The file's content.

    Returns:
        set[str]: The references, as `postgres:TAG@sha256:DIGEST` or a bare `postgres:TAG`.
    """
    return {
        "".join(reference.split('"')).replace(" ", "").replace("\n", "")
        for reference in findall(IMAGE_PATTERN, text)
    }


def test_same_postgres_image_everywhere() -> None:
    """
    Every file pins the same tag and digest as tests/conftest.py.
    """
    assert "latest" not in POSTGRES_IMAGE
    assert "@sha256:" in POSTGRES_IMAGE

    for path in PINNED_IN:
        assert references((ROOT / path).read_text()) == {POSTGRES_IMAGE}, path
