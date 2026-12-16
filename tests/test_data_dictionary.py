"""
Data Dictionary Tests

The README's "Data Model" against the real database, in the three languages: tables, columns, types,
`NULL`, defaults, indexes and foreign keys. In English each description starts with the comment
that the database has, so neither can change without the other.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Final

from pytest import mark

from dummy_user_manager.db import Connection
from dummy_user_manager.db.engines.mysql import MySQLConnection
from dummy_user_manager.db.mysql_ddl import TABLE_COMMENT

from .test_migrations import comments

ROOT: Final[Path] = Path(__file__).parents[1]
TITLES: Final[dict[str, str]] = {
    "README.md": "Data Model",
    "README.pt-BR.md": "Modelo de dados",
    "README.es-419.md": "Modelo de datos",
}
NOT_EMPTY: Final[set[str]] = {"No", "Não"}
# How PostgreSQL's catalog writes a type or a default, and how the README does.
POSTGRESQL_NAMES: Final[dict[str, str]] = {
    "timestamp with time zone": "TIMESTAMPTZ",
    "'user'::text": "'user'",
}
# How MySQL writes each default of the README. It has none for an ID.
MYSQL_DEFAULTS: Final[dict[str, str | None]] = {
    "'user'": "user",
    "true": "1",
    "false": "0",
    "0": "0",
    "now()": "CURRENT_TIMESTAMP(6)",
    "gen_random_uuid()": None,
}

# A row of a table: its cells.
type Row = list[str]


def data_model(name: str) -> str:
    """
    Return the section of a README about the data model.

    Args:
        name (str): The file.

    Returns:
        str: The section, without its title.
    """
    text: str = (ROOT / name).read_text(encoding="utf-8")

    return text.split(f"\n## {TITLES[name]}\n")[1].split("\n---\n")[0]


def markdown_tables(text: str) -> list[list[Row]]:
    """
    Return the tables of a text, without their headers.

    Args:
        text (str): The Markdown.

    Returns:
        list[list[Row]]: The rows of each table.
    """
    return [
        [[cell.strip() for cell in line.strip("|").split(" | ")] for line in block.splitlines()[2:]]
        for block in re.findall(r"(?:^\|.*\n?)+", text, re.MULTILINE)
    ]


def code(cell: str) -> str | None:
    """
    Return the first code of a cell.

    Args:
        cell (str): The cell.

    Returns:
        str | None: What is between the backticks, or None without any.
    """
    found: re.Match[str] | None = re.search(r"`([^`]+)`", cell)

    return found.group(1) if found else None


def dictionary(name: str) -> dict[str, tuple[str, list[Row]]]:
    """
    Return what a README says about each table of the database.

    Args:
        name (str): The file.

    Returns:
        dict[str, tuple[str, list[Row]]]: Each table to its introduction and its columns' rows.
    """
    parts: list[str] = re.split(r"^### ", data_model(name), flags=re.MULTILINE)

    return {
        title.strip("`"): (body.strip(), markdown_tables(body)[0])
        for title, _, body in (part.partition("\n") for part in parts[1:])
        if title.startswith("`")
    }


@mark.parametrize("name", TITLES)
def test_columns(db: Connection, name: str) -> None:
    """
    Every table and column is there, in order, with its type, whether it takes NULL and its default.

    Args:
        db (Connection): The test database connection fixture.
        name (str): The README.
    """
    is_mysql: bool = isinstance(db, MySQLConnection)
    rows: list[tuple[Any, ...]] = db.execute(
        "SELECT table_name, column_name, "
        + ("column_type" if is_mysql else "data_type")
        + ", is_nullable, column_default FROM information_schema.columns "
        f"WHERE table_schema = {'DATABASE()' if is_mysql else 'CURRENT_SCHEMA()'} "
        "AND table_name <> 'alembic_version' ORDER BY table_name, ordinal_position"
    ).fetchall()
    real: list[tuple[Any, ...]] = [
        (
            table,
            column,
            POSTGRESQL_NAMES.get(type_, type_.upper()),
            nullable == "NO",
            POSTGRESQL_NAMES.get(default, default),
        )
        for table, column, type_, nullable, default in rows
    ]
    written: list[tuple[Any, ...]] = []

    for table, (_, columns) in sorted(dictionary(name).items()):
        for column, postgresql, mysql, empty, default, _ in columns:
            value: str | None = code(default)

            if is_mysql and value is not None:
                value = MYSQL_DEFAULTS[value]

            written.append(
                (
                    table,
                    code(column),
                    code(mysql if is_mysql else postgresql),
                    empty in NOT_EMPTY,
                    value,
                )
            )

    assert written == real


def test_descriptions(db: Connection) -> None:
    """
    In English, each description starts with the comment of the database.

    Args:
        db (Connection): The test database connection fixture.
    """
    written: dict[str, str] = {}

    for table, (introduction, columns) in dictionary("README.md").items():
        written[table] = f"{TABLE_COMMENT}: {' '.join(introduction.split())}"
        written |= {f"{table}.{code(row[0])}": row[-1].replace("`", "") for row in columns}

    real: dict[str, str | None] = comments(db)

    assert set(written) == set(real)
    assert {
        name: text for name, text in real.items() if not text or not written[name].startswith(text)
    } == {}


@mark.parametrize("name", TITLES)
def test_indexes_and_foreign_keys(db: Connection, name: str) -> None:
    """
    Every index and foreign key is there, on its table, and the one that only MySQL has says so.

    Args:
        db (Connection): The test database connection fixture.
        name (str): The README.
    """
    indexes, foreign_keys = markdown_tables(data_model(name))[-2:]
    is_mysql: bool = isinstance(db, MySQLConnection)
    real: list[tuple[Any, ...]] = db.execute(
        "SELECT DISTINCT IF(index_name = 'PRIMARY', CONCAT(table_name, '_pkey'), index_name), "
        "table_name FROM information_schema.statistics WHERE table_schema = DATABASE()"
        if is_mysql
        else "SELECT indexname, tablename FROM pg_indexes WHERE schemaname = CURRENT_SCHEMA()"
    ).fetchall()
    written: set[tuple[str | None, str]] = {
        (code(index), (code(on) or "").split(" ")[0])
        for index, on, _ in indexes
        if is_mysql or "MySQL" not in on
    }

    assert written == {row for row in real if row[1] != "alembic_version"}

    real = db.execute(
        "SELECT constraint_name FROM information_schema.referential_constraints "
        f"WHERE constraint_schema = {'DATABASE()' if is_mysql else 'CURRENT_SCHEMA()'}"
    ).fetchall()

    assert {code(row[0]) for row in foreign_keys} == {row[0] for row in real}
