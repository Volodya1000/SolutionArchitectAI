"""Preserve existing chat IDs and subjects, and open historical chats by default."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0023_discussion_state"
down_revision: Final[str] = "0022_question_creation_time"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.add_column("chats", sa.Column("state", sa.String(), nullable=False, server_default="open"))
    op.add_column(
        "chats", sa.Column("state_revision", sa.Integer(), nullable=False, server_default="0")
    )
    op.create_check_constraint("ck_chats_state", "chats", "state IN ('open', 'closed')")
    op.create_check_constraint("ck_chats_state_revision", "chats", "state_revision >= 0")
    op.create_table(
        "discussion_state_operations",
        sa.Column("operation_id", sa.Uuid(), primary_key=True),
        sa.Column("chat_id", sa.Uuid(), sa.ForeignKey("chats.id"), nullable=False),
        sa.Column("command_json", sa.String(), nullable=False),
        sa.Column("result_json", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_discussion_state_operations_chat_id", "discussion_state_operations", ["chat_id"]
    )


def downgrade() -> None:
    op.drop_table("discussion_state_operations")
    op.drop_constraint("ck_chats_state_revision", "chats")
    op.drop_constraint("ck_chats_state", "chats")
    op.drop_column("chats", "state_revision")
    op.drop_column("chats", "state")
