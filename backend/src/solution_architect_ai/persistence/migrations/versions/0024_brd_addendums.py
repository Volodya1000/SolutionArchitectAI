"""Persist authored BRD addendums and their pinned evidence."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0024_brd_addendums"
down_revision: Final[str] = "0023_discussion_state"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.create_table(
        "brd_addendums",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id"), nullable=False),
        sa.Column("operation_id", sa.Uuid(), nullable=False),
        sa.Column(
            "source_version_id",
            sa.Uuid(),
            sa.ForeignKey("document_versions.version_id"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload_digest", sa.String(64), nullable=False),
        sa.Column("snapshot_json", sa.String(), nullable=False),
        sa.UniqueConstraint("task_id", "operation_id"),
        sa.Index("ix_brd_addendums_task_id", "task_id"),
        sa.Index("ix_brd_addendums_source_version_id", "source_version_id"),
    )


def downgrade() -> None:
    op.drop_table("brd_addendums")
