"""Remember first catalogue import receipts in the same transaction as the draft."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0025_catalog_imports"
down_revision: Final[str] = "0022_question_creation_time"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.create_table(
        "architecture_catalog_imports",
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("payload_digest", sa.String(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )


def downgrade() -> None:
    op.drop_table("architecture_catalog_imports")
