"""
Personal access tokens

Only adds a table, so 3.x pods keep running on this schema during a rolling update.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import Final

from alembic import op

revision: Final[str] = "0002"
down_revision: Final[str | None] = "0001"
branch_labels: Final[str | None] = None
depends_on: Final[str | None] = None

# Deleting a user deletes their tokens in the same statement.
CREATE_PERSONAL_ACCESS_TOKENS: Final[str] = """
CREATE TABLE personal_access_tokens (
    id           UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    name         TEXT        NOT NULL,
    token_hash   TEXT        NOT NULL,
    scope        TEXT        NOT NULL,
    expires_at   TIMESTAMPTZ NOT NULL,
    last_used_at TIMESTAMPTZ,
    revoked_at   TIMESTAMPTZ,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT personal_access_tokens_token_hash_key UNIQUE (token_hash),
    CONSTRAINT personal_access_tokens_scope_check CHECK (scope IN ('read', 'read:write'))
)
"""

CREATE_PERSONAL_ACCESS_TOKENS_USER_INDEX: Final[str] = """
CREATE INDEX personal_access_tokens_user_id_idx ON personal_access_tokens (user_id)
"""


def upgrade() -> None:
    """
    Create the table and its index.
    """
    op.execute(CREATE_PERSONAL_ACCESS_TOKENS)
    op.execute(CREATE_PERSONAL_ACCESS_TOKENS_USER_INDEX)


def downgrade() -> None:
    """
    Drop the table (its indexes go with it).
    """
    op.execute("DROP TABLE personal_access_tokens")
