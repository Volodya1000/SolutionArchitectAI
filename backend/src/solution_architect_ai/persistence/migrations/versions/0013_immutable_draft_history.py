from typing import Final

from alembic import op

revision: Final[str] = "0013_immutable_draft_history"
down_revision: Final[str] = "0012_architecture_publication"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE
        ON architecture_draft_revisions FOR EACH ROW
        EXECUTE FUNCTION immutable_architecture_record()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER immutable_history ON architecture_draft_revisions")
