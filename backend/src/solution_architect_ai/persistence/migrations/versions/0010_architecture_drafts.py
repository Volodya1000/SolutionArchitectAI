from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0010_architecture_drafts"
down_revision: Final[str] = "0009_conflict_assessments"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.create_table(
        "architecture_drafts",
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id"), primary_key=True),
        sa.Column("version", sa.Integer(), nullable=False),
    )
    op.create_table(
        "architecture_draft_revisions",
        sa.Column(
            "task_id", sa.Uuid(), sa.ForeignKey("architecture_drafts.task_id"), primary_key=True
        ),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("last_valid_version", sa.Integer(), nullable=True),
        sa.Column("raw_bytes", sa.LargeBinary(), nullable=False),
        sa.Column("canonical_json", sa.Text(), nullable=True),
        sa.Column("validation_json", sa.Text(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=False),
        sa.Column("author_name", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("architecture_draft_revisions")
    op.drop_table("architecture_drafts")
