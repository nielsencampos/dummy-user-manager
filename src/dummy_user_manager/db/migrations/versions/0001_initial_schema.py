"""
Initial schema: users and refresh_tokens

Revision ID: 0001
Revises:
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Final

from alembic import op

revision: Final[str] = "0001"
down_revision: Final[str | None] = None
branch_labels: Final[str | None] = None
depends_on: Final[str | None] = None

# Emails are stored lowercase (the schemas normalize them); the unique index is on lower(email)
# anyway, so no casing slip in a future write path can create two accounts for one address.
CREATE_USERS: Final[str] = """
CREATE TABLE users (
    id                    UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name                  TEXT        NOT NULL,
    email                 TEXT        NOT NULL,
    password              TEXT        NOT NULL,
    role                  TEXT        NOT NULL DEFAULT 'user',
    is_active             BOOLEAN     NOT NULL DEFAULT TRUE,
    is_blocked            BOOLEAN     NOT NULL DEFAULT FALSE,
    failed_login_attempts INTEGER     NOT NULL DEFAULT 0,
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_role_check CHECK (role IN ('admin', 'user')),
    CONSTRAINT users_failed_login_attempts_check CHECK (failed_login_attempts >= 0)
)
"""

CREATE_USERS_EMAIL_INDEX: Final[str] = """
CREATE UNIQUE INDEX users_email_key ON users (lower(email))
"""

# Deleting a user deletes their tokens in the same statement.
CREATE_REFRESH_TOKENS: Final[str] = """
CREATE TABLE refresh_tokens (
    token_hash TEXT        PRIMARY KEY,
    user_id    UUID        NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
)
"""

CREATE_REFRESH_TOKENS_USER_INDEX: Final[str] = """
CREATE INDEX refresh_tokens_user_id_idx ON refresh_tokens (user_id)
"""


def upgrade() -> None:
    """
    Create both tables and their indexes.
    """
    op.execute(CREATE_USERS)
    op.execute(CREATE_USERS_EMAIL_INDEX)
    op.execute(CREATE_REFRESH_TOKENS)
    op.execute(CREATE_REFRESH_TOKENS_USER_INDEX)


def downgrade() -> None:
    """
    Drop both tables (their indexes go with them).
    """
    op.execute("DROP TABLE refresh_tokens")
    op.execute("DROP TABLE users")
