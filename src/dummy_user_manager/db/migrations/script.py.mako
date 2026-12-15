"""
${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}
"""

from __future__ import annotations

from typing import Final

from alembic import op

revision: Final[str] = ${repr(up_revision)}
down_revision: Final[str | None] = ${repr(down_revision)}
branch_labels: Final[str | None] = ${repr(branch_labels)}
depends_on: Final[str | None] = ${repr(depends_on)}


def upgrade() -> None:
    """
    Apply this revision. Write it for both engines: see mysql_ddl.is_mysql() and revision 0003.
    """
    ${upgrades if upgrades else 'pass'}


def downgrade() -> None:
    """
    Revert this revision.
    """
    ${downgrades if downgrades else 'pass'}
