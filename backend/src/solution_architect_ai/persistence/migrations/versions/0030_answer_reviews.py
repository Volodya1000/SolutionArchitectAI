"""Append answer reviews to pinned question discussions."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0030_answer_reviews"
down_revision: Final[str] = "0029_architecture_checks"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.create_table(
        "answer_reviews",
        sa.Column("chat_id", sa.Uuid(), sa.ForeignKey("discussions.chat_id"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("event_json", sa.String(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("answer_reviews")
