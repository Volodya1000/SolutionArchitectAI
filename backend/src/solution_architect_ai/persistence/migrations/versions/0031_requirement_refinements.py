"""Keep requirement approvals separate from source requirements and addendum publication."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0031_requirement_refinements"
down_revision: Final[str] = "0030_answer_reviews"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.add_column(
        "brd_addendums",
        sa.Column("installed", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_table(
        "requirement_refinements",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("requirements_extractions.id"), nullable=False
        ),
        sa.Column("requirement_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", sa.String(), nullable=False),
        sa.UniqueConstraint("task_id", "run_id", "requirement_id", "revision"),
    )
    op.create_table(
        "requirement_refinement_reviews",
        sa.Column("chat_id", sa.Uuid(), sa.ForeignKey("discussions.chat_id"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("event_json", sa.String(), nullable=False),
    )


def downgrade() -> None:
    op.drop_column("brd_addendums", "installed")
    op.drop_table("requirement_refinement_reviews")
    op.drop_table("requirement_refinements")
