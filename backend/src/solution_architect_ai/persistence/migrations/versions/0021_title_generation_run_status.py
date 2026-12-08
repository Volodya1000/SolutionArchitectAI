"""Reuse run statuses; a manual title has no generation operation."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0021_title_generation_run_status"
down_revision: Final[str] = "0020_llm_chat_titles"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.alter_column(
        "chats",
        "title_state",
        new_column_name="title_generation_status",
        existing_type=sa.String(),
        nullable=True,
        server_default=None,
    )
    op.execute("""
        UPDATE chats SET title_generation_status = CASE title_generation_status
            WHEN 'manual' THEN NULL
            WHEN 'pending' THEN 'queued'
            ELSE title_generation_status
        END
    """)


def downgrade() -> None:
    op.execute("""
        UPDATE chats SET title_generation_status = CASE
            WHEN title_generation_status IS NULL THEN 'manual'
            WHEN title_generation_status = 'queued' THEN 'pending'
            ELSE title_generation_status
        END
    """)
    op.alter_column(
        "chats",
        "title_generation_status",
        new_column_name="title_state",
        existing_type=sa.String(),
        nullable=False,
        server_default="manual",
    )
