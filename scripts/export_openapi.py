"""
Export OpenAPI

Writes api/openapi.yaml, the frozen contract of the API, from the FastAPI app. A test compares the
file with the app, so CI fails when one changes without the other.

Usage:
    uv run python scripts/export_openapi.py
"""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any, Final

from yaml import safe_dump

from dummy_user_manager.main import app

CONTRACT: Final[Path] = Path(__file__).parents[1] / "api" / "openapi.yaml"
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


def main() -> None:
    """
    Write the contract.
    """
    CONTRACT.parent.mkdir(exist_ok=True)
    CONTRACT.write_text(render(contract()), encoding="utf-8")

    print(f"  ✓ {CONTRACT.relative_to(Path.cwd())}")


if __name__ == "__main__":
    main()
