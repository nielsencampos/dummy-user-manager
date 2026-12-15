"""
Clean Script

Removes the project's own Python cache files, tool caches and logs. It never touches the virtual
environment, another folder of the project (a git worktree, the data) or a cache shared with other
projects, such as uv's and pre-commit's.

Usage:
    uv run clean
"""

from __future__ import annotations

from pathlib import Path
from shutil import rmtree
from typing import Final

# The folders with Python code, the only ones searched for bytecode.
CODE_FOLDERS: Final[tuple[str, ...]] = ("src", "tests", "qa", "scripts")
# What the tools leave at the root of the project.
TOOL_CACHES: Final[tuple[str, ...]] = (".pytest_cache", ".ruff_cache", "pytest_out.txt")
# The default LOGS_PATH; loguru compresses the rotated files.
LOGS_FOLDER: Final[str] = "logs"
LOG_PATTERNS: Final[tuple[str, ...]] = ("*.log", "*.zip")


def remove_path(path: Path) -> None:
    """
    Remove the specified path, whether it is a file or a directory.

    Args:
        path (Path): The file or directory to remove.
    """
    if path.is_dir():
        rmtree(path)

        print(f"  ✓ Removed: {path}")
    elif path.is_file():
        path.unlink()

        print(f"  ✓ Removed: {path}")


def clean_pycache(root: Path) -> None:
    """
    Remove the __pycache__ directories and .pyc files of the project's code.

    Args:
        root (Path): The project's root directory.
    """
    print("\n🐍 Cleaning Python cache...")

    for folder in CODE_FOLDERS:
        for pattern in ("__pycache__", "*.pyc"):
            for path in list((root / folder).rglob(pattern)):
                remove_path(path)


def clean_logs(root: Path) -> None:
    """
    Remove the log files and their compressed archives from the logs directory.

    Args:
        root (Path): The project's root directory.
    """
    print("\n📄 Cleaning log files...")

    for pattern in LOG_PATTERNS:
        for path in list((root / LOGS_FOLDER).glob(pattern)):
            remove_path(path)


def clean_tool_caches(root: Path) -> None:
    """
    Remove the pytest and Ruff caches, and pytest_out.txt, from the project's root.

    Args:
        root (Path): The project's root directory.
    """
    print("\n🗑️  Cleaning tool caches...")

    for name in TOOL_CACHES:
        remove_path(root / name)


def main() -> None:
    """
    Run the full cleanup sequence from the current working directory, the project's root.
    """
    root: Path = Path.cwd()

    print(f"🧹 Starting cleanup in: {root}")

    clean_pycache(root)
    clean_tool_caches(root)
    clean_logs(root)

    print("\n✅ Cleanup complete!\n")


if __name__ == "__main__":
    main()
