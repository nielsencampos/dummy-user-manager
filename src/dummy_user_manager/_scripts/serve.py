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
from typing import Final

from dotenv import load_dotenv
from uvicorn import run

from dummy_user_manager.core import ConfigurationError, load_log_level, load_port

# How long a stop waits for the requests in progress. With no limit, a client that never ends its
# request keeps the process alive. Below the 30 seconds that Kubernetes waits before it kills it.
SHUTDOWN_TIMEOUT_SECONDS: Final[int] = 25
# Anybody can send headers, and uvicorn's default parser takes any number of them: two hundred
# requests with 1 MB of them, at once, were enough to kill a pod of 256 MB. Only h11 has a limit.
# It is not exact: what comes whole in one read may be a little larger.
MAX_HEADER_BYTES: Final[int] = 16 * 1024


def main() -> None:
    """
    Start the Uvicorn server with settings from environment variables and from `.env`. A variable
    set in both keeps the environment's value.
    """
    env_file: Path = Path.cwd() / ".env"

    if env_file.is_file():
        load_dotenv(env_file)  # before reading any setting; the app then finds them all too

    try:
        log_level: str = load_log_level().lower()  # the app's level, as uvicorn spells it
        port: int = load_port()
    except ConfigurationError as exception:
        print(f"  ✗ {exception}", file=sys.stderr)
        sys_exit(1)

    host: str = getenv("HOST") or "127.0.0.1"  # empty would listen on every interface
    reload: bool = getenv("RELOAD", "false").lower() == "true"

    run(
        "dummy_user_manager.main:app",
        host=host,
        port=port,
        log_level=log_level,
        reload=reload,
        access_log=False,  # its lines have the query, and so the name or email of a filter
        timeout_graceful_shutdown=SHUTDOWN_TIMEOUT_SECONDS,
        http="h11",
        h11_max_incomplete_event_size=MAX_HEADER_BYTES,
    )


if __name__ == "__main__":
    main()
