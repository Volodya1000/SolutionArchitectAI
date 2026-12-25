"""Keep independent archive markers beside immutable BRD contents."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0036_document_archive"
down_revision: Final[str] = "0035_chat_source_checks"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    for table in ("documents", "document_versions"):
        op.add_column(table, sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    for table in ("document_versions", "documents"):
        op.drop_column(table, "archived_at")
