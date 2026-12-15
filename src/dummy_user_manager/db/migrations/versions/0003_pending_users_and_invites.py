"""
Users without a password, and the invites with which they set it

Only adds: a column with a default and a table. So 3.x pods keep running on this schema during a
rolling update, though they do not know that a user is pending.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import Final

from alembic import op

from dummy_user_manager.db import mysql_ddl

revision: Final[str] = "0003"
down_revision: Final[str | None] = "0002"
branch_labels: Final[str | None] = None
depends_on: Final[str | None] = None

# A pending user still has a password hash, of a random secret nobody knows.
ADD_IS_PENDING: Final[str] = """
ALTER TABLE users ADD COLUMN is_pending BOOLEAN NOT NULL DEFAULT FALSE
"""

# The primary key is the user, so nobody has two invites. Deleting a user deletes theirs.
CREATE_USER_INVITES: Final[str] = """
CREATE TABLE user_invites (
    user_id     UUID        PRIMARY KEY REFERENCES users (id) ON DELETE CASCADE,
    invite_hash TEXT        NOT NULL,
    expires_at  TIMESTAMPTZ NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT user_invites_invite_hash_key UNIQUE (invite_hash)
)
"""


MYSQL_USER_INVITES: Final[str] = """
    user_id     BINARY(16)  NOT NULL PRIMARY KEY,
    invite_hash VARCHAR(64) NOT NULL,
    expires_at  DATETIME(6) NOT NULL,
    created_at  DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY user_invites_invite_hash_key (invite_hash),
    CONSTRAINT user_invites_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
"""


def upgrade() -> None:
    """
    Add the column and create the table.
    """
    if mysql_ddl.is_mysql():
        if not mysql_ddl.has_column("users", "is_pending"):
            op.execute(ADD_IS_PENDING)

        mysql_ddl.create_table("user_invites", MYSQL_USER_INVITES)

        return

    op.execute(ADD_IS_PENDING)
    op.execute(CREATE_USER_INVITES)


def downgrade() -> None:
    """
    Drop the table and the column. A pending user becomes one whose password nobody knows, until an
    admin sets it.
    """
    if mysql_ddl.is_mysql():
        op.execute("DROP TABLE IF EXISTS user_invites")

        if mysql_ddl.has_column("users", "is_pending"):
            op.execute("ALTER TABLE users DROP COLUMN is_pending")

        return

    op.execute("DROP TABLE user_invites")
    op.execute("ALTER TABLE users DROP COLUMN is_pending")
