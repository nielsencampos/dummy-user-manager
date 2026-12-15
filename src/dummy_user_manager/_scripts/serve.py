"""
Serve Script

Starts the Dummy User Manager API with Uvicorn.
Configuration is read from environment variables with sensible defaults, and from a `.env`
file in the current directory when there is one.

Usage:
    uv run serve
"""

from __future__ import annotations

import sys
from os import getenv
from pathlib import Path
from sys import exit as sys_exit

from uvicorn import run

from dummy_user_manager.core import ConfigurationError, load_log_level


def main() -> None:
    """
    Start the Uvicorn server with settings from environment variables.
    """
    try:
        log_level: str = load_log_level().lower()  # the app's level, as uvicorn spells it
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)
        sys_exit(1)

    host: str = getenv("HOST", "127.0.0.1")
    port: int = int(getenv("PORT", "8000"))
    reload: bool = getenv("RELOAD", "false").lower() == "true"
    env_file: Path = Path.cwd() / ".env"

    run(
        "dummy_user_manager.main:app",
        host=host,
        port=port,
        log_level=log_level,
        reload=reload,
        env_file=env_file if env_file.is_file() else None,
    )


if __name__ == "__main__":
    main()
