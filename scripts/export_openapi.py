"""
Export OpenAPI

Writes api/openapi.yaml, the frozen contract of the API, from the FastAPI app, and the same schema
as JSON for the Go API, which embeds it and serves it, with a copy of the pages that show it. A test
compares the files with the app, so CI fails when one changes without the other.

Usage:
    uv run python scripts/export_openapi.py
"""

from __future__ import annotations

from copy import deepcopy
from json import dumps
from pathlib import Path
from typing import Any, Final

from yaml import safe_dump

from dummy_user_manager.api.docs import PAGES
from dummy_user_manager.main import app

ROOT: Final[Path] = Path(__file__).parents[1]
CONTRACT: Final[Path] = ROOT / "api" / "openapi.yaml"
# Inside the Go module, since go:embed cannot read above it.
GO_CONTRACT: Final[Path] = ROOT / "go" / "internal" / "api" / "openapi.json"
GO_PAGES: Final[Path] = ROOT / "go" / "internal" / "api" / "pages"
# The contract describes what the API does, not which release does it. Each API puts its own version
# here when it serves the schema, so a release bump does not change the file.
VERSION_PLACEHOLDER: Final[str] = "0.0.0"
HEADER: Final[str] = (
    "# The contract of the API, exported from the Python app. Do not edit it by hand: run\n"
    "#   uv run python scripts/export_openapi.py\n"
    "# info.version is a placeholder: each API serves its own version (docs/contract.md).\n"
)


def contract() -> dict[str, Any]:
    """
    Build the contract: the app's OpenAPI schema, with a placeholder for its version.

    Returns:
        dict[str, Any]: The schema.
    """
    schema: dict[str, Any] = deepcopy(app.openapi())
    schema["info"]["version"] = VERSION_PLACEHOLDER

    return schema


def render(schema: dict[str, Any]) -> str:
    """
    Write a schema as YAML, with its keys in the app's order.

    Args:
        schema (dict[str, Any]): The schema.

    Returns:
        str: The content of the file.
    """
    return HEADER + safe_dump(schema, sort_keys=False, allow_unicode=True, width=100)


def render_json(schema: dict[str, Any]) -> str:
    """
    Write a schema as JSON, for the Go API.

    Args:
        schema (dict[str, Any]): The schema.

    Returns:
        str: The content of the file.
    """
    return dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    """
    Write the contract, in both formats.
    """
    schema: dict[str, Any] = contract()

    for path, content in ((CONTRACT, render(schema)), (GO_CONTRACT, render_json(schema))):
        path.parent.mkdir(exist_ok=True)
        path.write_text(content, encoding="utf-8")

        print(f"  ✓ {path.relative_to(ROOT)}")

    for page in PAGES.glob("*.html"):
        (GO_PAGES / page.name).write_bytes(page.read_bytes())

        print(f"  ✓ {(GO_PAGES / page.name).relative_to(ROOT)}")


if __name__ == "__main__":
    main()
