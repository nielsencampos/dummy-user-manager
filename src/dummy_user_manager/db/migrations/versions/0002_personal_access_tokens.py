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

from dummy_user_manager.db import mysql_ddl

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


MYSQL_PERSONAL_ACCESS_TOKENS: Final[str] = """
    id           BINARY(16)   NOT NULL PRIMARY KEY,
    user_id      BINARY(16)   NOT NULL,
    name         VARCHAR(100) NOT NULL,
    token_hash   VARCHAR(64)  NOT NULL,
    scope        VARCHAR(16)  NOT NULL,
    expires_at   DATETIME(6)  NOT NULL,
    last_used_at DATETIME(6),
    revoked_at   DATETIME(6),
    created_at   DATETIME(6)  NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    UNIQUE KEY personal_access_tokens_token_hash_key (token_hash),
    KEY personal_access_tokens_user_id_idx (user_id),
    CONSTRAINT personal_access_tokens_scope_check CHECK (scope IN ('read', 'read:write')),
    CONSTRAINT personal_access_tokens_user_id_fkey
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
"""


def upgrade() -> None:
    """
    Create the table and its index.
    """
    if mysql_ddl.is_mysql():
        mysql_ddl.create_table("personal_access_tokens", MYSQL_PERSONAL_ACCESS_TOKENS)

        return

    op.execute(CREATE_PERSONAL_ACCESS_TOKENS)
    op.execute(CREATE_PERSONAL_ACCESS_TOKENS_USER_INDEX)


def downgrade() -> None:
    """
    Drop the table (its indexes go with it).
    """
    if mysql_ddl.is_mysql():
        op.execute("DROP TABLE IF EXISTS personal_access_tokens")

        return

    op.execute("DROP TABLE personal_access_tokens")
