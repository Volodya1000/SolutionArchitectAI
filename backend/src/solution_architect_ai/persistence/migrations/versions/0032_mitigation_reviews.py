"""Keep risk mitigation proposals and receipts separate from assumption verification."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0032_mitigation_reviews"
down_revision: Final[str] = "0031_requirement_refinements"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.create_table(
        "mitigation_reviews",
        sa.Column("risk_id", sa.Uuid(), sa.ForeignKey("clarification_risks.id"), primary_key=True),
        sa.Column("version", sa.Integer(), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("event_json", sa.String(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("mitigation_reviews")
