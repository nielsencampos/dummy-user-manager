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


def upgrade() -> None:
    """
    Add the column and create the table.
    """
    op.execute(ADD_IS_PENDING)
    op.execute(CREATE_USER_INVITES)


def downgrade() -> None:
    """
    Drop the table and the column. A pending user becomes one whose password nobody knows, until an
    admin sets it.
    """
    op.execute("DROP TABLE user_invites")
    op.execute("ALTER TABLE users DROP COLUMN is_pending")
