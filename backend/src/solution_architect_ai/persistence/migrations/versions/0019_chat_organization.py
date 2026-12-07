"""Keep manual chat titles and task-scoped pins."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0019_chat_organization"
down_revision: Final[str] = "0018_proposal_applicability"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    # Preserve all existing names; only new unnamed chats opt into automatic titles.
    op.add_column(
        "chats",
        sa.Column("automatic_title", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "chats", sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    op.drop_column("chats", "pinned")
    op.drop_column("chats", "automatic_title")
