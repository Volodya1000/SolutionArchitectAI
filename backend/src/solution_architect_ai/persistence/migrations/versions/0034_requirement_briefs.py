"""Keep register wording separate from source evidence, decisions and snapshots."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0034_requirement_briefs"
down_revision: Final[str] = "0033_task_branch_names"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.create_table(
        "requirement_briefs",
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("requirements_extractions.id"), primary_key=True
        ),
        sa.Column("requirement_id", sa.Uuid(), sa.ForeignKey("requirements.id"), primary_key=True),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("text", sa.String(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("requirement_briefs")
