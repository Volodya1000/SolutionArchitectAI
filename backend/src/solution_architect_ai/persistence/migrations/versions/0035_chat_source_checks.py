"""Distinguish local source checks from model output without changing the configured model."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0035_chat_source_checks"
down_revision: Final[str] = "0034_requirement_briefs"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.add_column(
        "runs", sa.Column("source_check", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.drop_column("runs", "source_check")
