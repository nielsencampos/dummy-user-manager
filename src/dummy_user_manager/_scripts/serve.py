"""
Serve Script

Starts the Dummy User Manager API with Uvicorn.
Configuration is read from environment variables with sensible defaults.

Usage:
    uv run serve
"""

from __future__ import annotations

from os import getenv

from uvicorn import run


def main() -> None:
    """
    Start the Uvicorn server with settings from environment variables.
    """
    host: str = getenv("HOST", "0.0.0.0")
    port: int = int(getenv("PORT", "8000"))
    log_level: str = getenv("LOG_LEVEL", "info").lower()
    reload: bool = getenv("RELOAD", "false").lower() == "true"

    run(
        "dummy_user_manager.main:app",
        host=host,
        port=port,
        log_level=log_level,
        reload=reload,
    )


if __name__ == "__main__":
    main()
