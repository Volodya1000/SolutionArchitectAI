"""Track one bounded model title task and protect manual names."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0020_llm_chat_titles"
down_revision: Final[str] = "0019_chat_organization"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.add_column(
        "chats", sa.Column("title_state", sa.String(), nullable=False, server_default="manual")
    )
    op.add_column(
        "chats", sa.Column("title_revision", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("chats", sa.Column("title_claimed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("chats", "title_claimed_at")
    op.drop_column("chats", "title_revision")
    op.drop_column("chats", "title_state")
