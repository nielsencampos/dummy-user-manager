"""
Clean Script

Removes Python cache files, tool caches, logs, and DuckDB WAL files.

Usage:
    uv run clean
"""

from __future__ import annotations

from pathlib import Path
from shutil import rmtree, which
from subprocess import CompletedProcess, run


def remove_path(path: Path) -> None:
    """
    Remove the specified path, whether it is a file or a directory.

    Args:
        path: The file or directory to remove.
    """
    if path.is_dir():
        rmtree(path)
        print(f"  ✓ Removed: {path}")
    elif path.is_file():
        path.unlink()
        print(f"  ✓ Removed: {path}")


def clean_pycache(root: Path) -> None:
    """
    Remove all __pycache__ directories and .pyc files under root.

    Args:
        root: The root directory to search recursively.
    """
    print("\n🐍 Cleaning Python cache...")

    for pycache in root.rglob("__pycache__"):
        remove_path(pycache)
    for pyc in root.rglob("*.pyc"):
        remove_path(pyc)


def clean_uv_cache() -> None:
    """
    Run `uv cache clean` to clear the uv package cache.
    """
    print("\n📦 Cleaning UV cache...")
    uv: str | None = which("uv")

    if uv is None:
        print("  ✗ uv not found in PATH.")
        return

    result: CompletedProcess[str] = run([uv, "cache", "clean"], capture_output=True, text=True)

    if result.returncode == 0:
        print("  ✓ UV cache cleared.")
    else:
        print(f"  ✗ Error: {result.stderr.strip()}")


def clean_precommit_cache() -> None:
    """
    Run `pre-commit clean` to clear the pre-commit environment cache.
    """
    print("\n🔧 Cleaning pre-commit cache...")
    precommit: str | None = which("pre-commit")

    if precommit is None:
        print("  ✗ pre-commit not found in PATH.")
        return

    result: CompletedProcess[str] = run([precommit, "clean"], capture_output=True, text=True)

    if result.returncode == 0:
        print("  ✓ pre-commit cache cleared.")
    else:
        print(f"  ✗ Error: {result.stderr.strip()}")


def clean_logs(root: Path) -> None:
    """
    Remove all .log and .zip files under root.

    Args:
        root: The root directory to search recursively.
    """
    print("\n📄 Cleaning log files...")

    for log_file in root.rglob("*.log"):
        remove_path(log_file)
    for zip_file in root.rglob("*.zip"):
        remove_path(zip_file)


def clean_tool_caches(root: Path) -> None:
    """
    Remove .pytest_cache, .ruff_cache directories and pytest_out.txt files under root.

    Args:
        root: The root directory to search recursively.
    """
    print("\n🗑️  Cleaning tool caches...")

    for name in (".pytest_cache", ".ruff_cache"):
        for path in root.rglob(name):
            remove_path(path)

    for pytest_out in root.rglob("pytest_out.txt"):
        remove_path(pytest_out)


def clean_jupyter(root: Path) -> None:
    """
    Remove all .ipynb_checkpoints directories under root.

    Args:
        root: The root directory to search recursively.
    """
    print("\n📓 Cleaning Jupyter checkpoints...")

    for path in root.rglob(".ipynb_checkpoints"):
        remove_path(path)


def clean_duckdb_wal(root: Path) -> None:
    """
    Remove leftover DuckDB WAL files under root.

    Args:
        root: The root directory to search recursively.
    """
    print("\n🦆 Cleaning DuckDB WAL files...")

    for wal_file in root.rglob("*.duckdb.wal"):
        remove_path(wal_file)


def main() -> None:
    """
    Run the full cleanup sequence from the current working directory.
    """
    root: Path = Path.cwd()
    print(f"🧹 Starting cleanup in: {root}")

    clean_pycache(root)
    clean_tool_caches(root)
    clean_uv_cache()
    clean_precommit_cache()
    clean_logs(root)
    clean_jupyter(root)
    clean_duckdb_wal(root)

    print("\n✅ Cleanup complete!\n")


if __name__ == "__main__":
    main()
