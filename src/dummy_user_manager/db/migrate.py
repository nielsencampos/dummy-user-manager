"""
Database Migrations

Runs the Alembic migrations that own the schema. The scripts live in the `migrations/` directory
next to this module, so they ship with the package and the image.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from alembic import command
from alembic.config import Config

from dummy_user_manager.core import load_database_url

SCRIPT_LOCATION: Final[Path] = Path(__file__).parent / "migrations"


def alembic_config(url: str | None = None) -> Config:
    """
    Build the Alembic configuration in code, without an alembic.ini.

    The URL goes through `attributes`, not the ini options, where the `%` of a URL-encoded
    password would be read as interpolation.

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.

    Returns:
        Config: The configuration env.py reads.

    Raises:
        ConfigurationError: If url is None and DATABASE_URL is missing or invalid.
    """
    config: Config = Config()

    config.set_main_option("script_location", str(SCRIPT_LOCATION))
    config.attributes["database_url"] = url or load_database_url()

    return config


def upgrade(url: str | None = None, revision: str = "head") -> None:
    """
    Migrate the database up to a revision.

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.
        revision (str): The target revision; the latest by default.
    """
    command.upgrade(alembic_config(url), revision)


def downgrade(url: str | None = None, revision: str = "base") -> None:
    """
    Migrate the database down to a revision. `base` drops every table the migrations created.

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.
        revision (str): The target revision; the empty database by default.
    """
    command.downgrade(alembic_config(url), revision)
