"""
Utils package: Setup logger module
"""

from __future__ import annotations

from datetime import UTC, datetime
from os import environ
from pathlib import Path
from sys import stdout

from loguru import logger

from dummy_user_manager.core import check_log_level


def setup_logger(level: str = "DEBUG") -> None:
    """
    Configure the logger for the application.

    Args:
        level (str): The logging level: DEBUG, INFO or WARNING, in any case.

    Raises:
        ConfigurationError: If the level is not one of those.
    """
    level = check_log_level(level)

    logger.remove()

    logger.add(
        stdout,
        level=level,
        format=(
            "<green>{time:YYYY-MM-DD HH:mm:ss}</green> | "
            "<level>{level: <8}</level> | "
            "<cyan>{name}</cyan>:<cyan>{line}</cyan> - "
            "<level>{message}</level>"
        ),
        colorize=True,
    )

    project_root: Path = Path(__file__).parents[3]
    logs_dir: str = environ.get("LOGS_PATH") or str(project_root / "logs")
    timestamp: str = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    logger_file_name: str = f"{logs_dir}/{timestamp}.log"

    logger.add(
        logger_file_name,
        level=level,
        rotation="8 MB",
        retention="7 days",
        compression="zip",
    )
