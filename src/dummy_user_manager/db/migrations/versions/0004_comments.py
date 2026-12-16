"""
A comment on every table and column

Whoever opens the database in a client or a data catalog understands it without the code. The same
texts are in the data dictionary of the README, and a test compares them.

Changes no type, default, index nor constraint, so 3.x pods keep running on this schema during a
rolling update.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-16
"""

from __future__ import annotations

from typing import Final

from alembic import op

from dummy_user_manager.db import mysql_ddl

revision: Final[str] = "0004"
down_revision: Final[str | None] = "0003"
branch_labels: Final[str | None] = None
depends_on: Final[str | None] = None

# No text has an apostrophe: they go into the SQL as they are.
TABLES: Final[dict[str, str]] = {
    "users": "One row per user of the API, including those who cannot log in now.",
    "refresh_tokens": (
        "One row per refresh token, which renews a login without the password and works once."
    ),
    "personal_access_tokens": (
        "One row per personal token, with which a program calls the API as its owner."
    ),
    "user_invites": "At most one invite per user without a password, to set the first one.",
}

TOKEN_HASH: Final[str] = "SHA-256 of the token. The token itself is never stored."
TOKEN_EXPIRES_AT: Final[str] = "The token stops working at this moment; stored in UTC."
TOKEN_CREATED_AT: Final[str] = "When the token was created; stored in UTC."

# Each column with its definition on MySQL, where a comment can only be changed together with it:
# whatever is left out is lost. They are the ones of the revisions that made the columns.
COLUMNS: Final[dict[str, dict[str, tuple[str, str]]]] = {
    "users": {
        "id": (
            "BINARY(16) NOT NULL",
            "Random UUID of the user, to which the other tables point.",
        ),
        "name": ("VARCHAR(255) NOT NULL", "Full name: at least first and last."),
        "email": (
            "VARCHAR(320) NOT NULL",
            "What the user logs in with, in lowercase; no two users have the same.",
        ),
        "password": ("VARCHAR(255) NOT NULL", "bcrypt hash, never the password itself."),
        "role": (
            "VARCHAR(16) NOT NULL DEFAULT 'user'",
            "An admin manages every user; a user, only their own account.",
        ),
        "is_active": (
            "BOOLEAN NOT NULL DEFAULT TRUE",
            "False when an admin turned the account off.",
        ),
        "is_blocked": (
            "BOOLEAN NOT NULL DEFAULT FALSE",
            "True after too many wrong passwords in a row, until an admin unblocks the user.",
        ),
        "failed_login_attempts": (
            "INTEGER NOT NULL DEFAULT 0",
            "Wrong passwords in a row; back to 0 at a login or when an admin unblocks the user.",
        ),
        "created_at": (
            "DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)",
            "When the user was created; stored in UTC.",
        ),
        "updated_at": (
            "DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)",
            (
                "Last change to the user. A login counts; a wrong password, only when it blocks "
                "the user. Stored in UTC."
            ),
        ),
        "is_pending": (
            "BOOLEAN NOT NULL DEFAULT FALSE",
            "True until the user has a password, set with an invite or by an admin.",
        ),
    },
    "refresh_tokens": {
        "token_hash": ("VARCHAR(64) NOT NULL", TOKEN_HASH),
        "user_id": ("BINARY(16) NOT NULL", "Who logged in; deleting the user deletes the token."),
        "expires_at": ("DATETIME(6) NOT NULL", TOKEN_EXPIRES_AT),
        "revoked_at": (
            "DATETIME(6)",
            "When the token was used or cancelled, empty if neither happened; stored in UTC.",
        ),
        "created_at": (
            "DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)",
            TOKEN_CREATED_AT,
        ),
    },
    "personal_access_tokens": {
        "id": (
            "BINARY(16) NOT NULL",
            "Random UUID that names the token in lists and logs; it gives no access.",
        ),
        "user_id": (
            "BINARY(16) NOT NULL",
            "The owner, as whom the token acts; deleting the user deletes the token.",
        ),
        "name": ("VARCHAR(100) NOT NULL", "Label chosen by the owner; it may repeat."),
        "token_hash": ("VARCHAR(64) NOT NULL", TOKEN_HASH),
        "scope": (
            "VARCHAR(16) NOT NULL",
            "What the token may do: read only looks, read:write also changes.",
        ),
        "expires_at": ("DATETIME(6) NOT NULL", TOKEN_EXPIRES_AT),
        "last_used_at": (
            "DATETIME(6)",
            "Last use, up to 5 minutes behind, empty if never used; stored in UTC.",
        ),
        "revoked_at": (
            "DATETIME(6)",
            "When the owner cancelled the token, empty if they did not; stored in UTC.",
        ),
        "created_at": (
            "DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)",
            TOKEN_CREATED_AT,
        ),
    },
    "user_invites": {
        "user_id": (
            "BINARY(16) NOT NULL",
            "Who the invite is for; deleting the user deletes the invite.",
        ),
        "invite_hash": (
            "VARCHAR(64) NOT NULL",
            "SHA-256 of the invite. The invite itself is never stored.",
        ),
        "expires_at": (
            "DATETIME(6) NOT NULL",
            "The invite stops working at this moment; stored in UTC.",
        ),
        "created_at": (
            "DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6)",
            "When the invite was created; stored in UTC.",
        ),
    },
}


def _comment_on_mysql(table: str, comment: str, columns: dict[str, str]) -> None:
    """
    Set the comments of a table and of its columns on MySQL.

    Both statements only change the catalog, and name the algorithm so that MySQL refuses them if
    they would do more: INSTANT fails when a definition has another type, size or NULL than the
    column (not another default: the tests compare those). Running them again changes nothing.

    Args:
        table (str): The table.
        comment (str): Its comment.
        columns (dict[str, str]): The name of each column to its definition and comment.
    """
    changes: str = ", ".join(f"MODIFY COLUMN {name} {sql}" for name, sql in columns.items())

    op.execute(f"ALTER TABLE {table} {changes}, ALGORITHM = INSTANT")
    # MySQL has no INSTANT for the comment of a table.
    op.execute(f"ALTER TABLE {table} COMMENT = '{comment}', ALGORITHM = INPLACE, LOCK = NONE")


def upgrade() -> None:
    """
    Write the comments. The one of a table starts with the mark that says whose table it is, which
    MySQL's migrations look for.
    """
    for table, text in TABLES.items():
        comment: str = f"{mysql_ddl.TABLE_COMMENT}: {text}"

        if mysql_ddl.is_mysql():
            _comment_on_mysql(
                table,
                comment,
                {
                    name: f"{definition} COMMENT '{column_comment}'"
                    for name, (definition, column_comment) in COLUMNS[table].items()
                },
            )

            continue

        op.execute(f"COMMENT ON TABLE {table} IS '{comment}'")

        for name, (_, column_comment) in COLUMNS[table].items():
            op.execute(f"COMMENT ON COLUMN {table}.{name} IS '{column_comment}'")


def downgrade() -> None:
    """
    Remove the comments. On MySQL a table goes back to having only the mark.
    """
    for table, columns in COLUMNS.items():
        if mysql_ddl.is_mysql():
            _comment_on_mysql(
                table,
                mysql_ddl.TABLE_COMMENT,
                {name: definition for name, (definition, _) in columns.items()},
            )

            continue

        op.execute(f"COMMENT ON TABLE {table} IS NULL")

        for name in columns:
            op.execute(f"COMMENT ON COLUMN {table}.{name} IS NULL")
