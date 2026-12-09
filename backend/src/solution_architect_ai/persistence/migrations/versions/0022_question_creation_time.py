"""Date new questions without inventing timestamps for historical records."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0022_question_creation_time"
down_revision: Final[str] = "0021_title_generation_run_status"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.add_column(
        "clarification_questions",
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=True),
    )
    # Setting the default separately leaves historical questions undated.
    op.alter_column("clarification_questions", "created_at", server_default=sa.func.now())


def downgrade() -> None:
    op.drop_column("clarification_questions", "created_at")
