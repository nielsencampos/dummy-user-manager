"""
Database Migrations

Runs the Alembic migrations that own the schema. The scripts live in the `migrations/` directory
next to this module, so they ship with the package and the image.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Final

from alembic import command
from alembic.config import Config
from alembic.script.revision import ResolutionError
from alembic.util import CommandError
from sqlalchemy.exc import DBAPIError

from dummy_user_manager.core import ConfigurationError, load_database_url

from .engines import ENGINES

SCRIPT_LOCATION: Final[Path] = Path(__file__).parent / "migrations"
# How long a migration waits for a table that another transaction uses. Meanwhile every request of
# the API waits behind it, so it is short: far above any transaction of the API, and below the 30
# seconds that a request waits for a connection of the pool, so that none fails because of it.
LOCK_WAIT_SECONDS: Final[int] = 10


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


@contextmanager
def _explained_errors() -> Iterator[None]:
    """
    Turn what may go wrong in a migration into an error that says what to look for.

    Yields:
        None: While the migrations run.

    Raises:
        ConfigurationError: If a table was still in use after LOCK_WAIT_SECONDS, or this version
            does not know the revision of the database.
    """
    try:
        yield
    except CommandError as exception:
        if not isinstance(exception.__cause__, ResolutionError):
            raise

        raise ConfigurationError(
            f"{exception}: this version does not know it, so a newer one migrated the database. "
            "Use that version, or downgrade the database with it first. Nothing was changed."
        ) from None
    except DBAPIError as exception:
        error: BaseException | None = exception.orig

        if error is None or not any(engine.is_lock_timeout(error) for engine in ENGINES):
            raise

        raise ConfigurationError(
            f"A table was still in use after {LOCK_WAIT_SECONDS} seconds: another connection has a "
            "transaction open on it, such as a database client that somebody left open or a "
            "backup. End it and run the migrations again."
        ) from None


def upgrade(url: str | None = None, revision: str = "head") -> None:
    """
    Migrate the database up to a revision.

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.
        revision (str): The target revision; the latest by default.

    Raises:
        ConfigurationError: If url is None and DATABASE_URL is missing or invalid, or a table was in
            use for too long.
    """
    with _explained_errors():
        command.upgrade(alembic_config(url), revision)


def downgrade(url: str | None = None, revision: str = "base") -> None:
    """
    Migrate the database down to a revision. `base` drops every table the migrations created.

    Args:
        url (str | None): The database's URL; DATABASE_URL when None.
        revision (str): The target revision; the empty database by default.

    Raises:
        ConfigurationError: If url is None and DATABASE_URL is missing or invalid, or a table was in
            use for too long.
    """
    with _explained_errors():
        command.downgrade(alembic_config(url), revision)
