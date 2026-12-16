"""
MySQL DDL

Helpers for the MySQL side of the migrations. MySQL commits every DDL statement at once, so a
revision that stops halfway leaves its first changes behind, with the version still the old one.
These skip what is already done, so running the migration again finishes it.
"""

from __future__ import annotations

from typing import Any, Final

from alembic import op
from sqlalchemy import Connection, text

# Put on every table by its revision, as its whole comment. Revision 0004 adds ": " and what the
# table keeps. A table without it belongs to something else: it is never taken for a leftover, and
# the CREATE TABLE fails.
TABLE_COMMENT: Final[str] = "dummy-user-manager"


def is_mysql() -> bool:
    """
    Tell whether the migration runs on MySQL.

    Returns:
        bool: True on MySQL, False on PostgreSQL.
    """
    return op.get_bind().dialect.name == "mysql"


def _exists(query: str, **parameters: Any) -> bool:
    """
    Tell whether a query on the current database's catalog finds anything.

    Args:
        query (str): The query, with named parameters.
        **parameters (Any): Their values.

    Returns:
        bool: True when there is a row.
    """
    bind: Connection = op.get_bind()

    return bind.execute(text(query), parameters).first() is not None


def create_table(name: str, columns: str) -> None:
    """
    Create a table, unless a run that stopped halfway already did.

    Args:
        name (str): The table.
        columns (str): Its columns, indexes and constraints.
    """
    if _exists(
        "SELECT 1 FROM information_schema.tables WHERE table_schema = DATABASE() "
        "AND table_name = :name AND (table_comment = :comment OR table_comment LIKE :longer)",
        name=name,
        comment=TABLE_COMMENT,
        longer=f"{TABLE_COMMENT}: %",
    ):
        return

    # The collation compares characters one by one, accents and case included, as PostgreSQL does.
    op.execute(
        f"CREATE TABLE {name} ({columns}) ENGINE = InnoDB DEFAULT CHARACTER SET utf8mb4 "
        f"COLLATE utf8mb4_0900_bin COMMENT = '{TABLE_COMMENT}'"
    )


def has_column(table: str, column: str) -> bool:
    """
    Tell whether a table has a column, to add or drop it only once.

    Args:
        table (str): The table.
        column (str): The column.

    Returns:
        bool: True when it does.
    """
    return _exists(
        "SELECT 1 FROM information_schema.columns WHERE table_schema = DATABASE() "
        "AND table_name = :table AND column_name = :column",
        table=table,
        column=column,
    )
