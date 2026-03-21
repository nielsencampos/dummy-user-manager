"""
Utils package: Setup logger module
"""

from __future__ import annotations

from datetime import UTC, datetime
from os import environ
from pathlib import Path
from sys import stdout

from loguru import logger


def setup_logger(level: str = "DEBUG") -> None:
    """
    Configure the logger for the application.

    Args:
        level (str): The logging level. Must be one of DEBUG, INFO, or WARNING.

    Raises:
        ValueError: If the provided level is not a valid option.
    """
    if level not in {"DEBUG", "INFO", "WARNING"}:
        raise ValueError(
            f"Invalid logging level: {level}. Valid levels are: DEBUG, INFO, WARNING."
        )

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
