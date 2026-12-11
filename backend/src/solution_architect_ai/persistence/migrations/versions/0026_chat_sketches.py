"""Immutable generated chat sketches, including the exact rendered artifacts."""

from typing import Final

from alembic import op

revision: Final[str] = "0026_chat_sketches"
down_revision: Final[str] = "0025_catalog_imports"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE chat_sketches (
            id uuid PRIMARY KEY REFERENCES messages(id),
            task_id uuid NOT NULL REFERENCES tasks(id),
            chat_id uuid NOT NULL REFERENCES chats(id),
            parent_id uuid REFERENCES chat_sketches(id),
            operation_id uuid NOT NULL,
            command_json text NOT NULL,
            result_json text NOT NULL,
            svg text NOT NULL,
            UNIQUE (chat_id, operation_id)
        );
        CREATE INDEX ix_chat_sketches_task_id ON chat_sketches(task_id);
        CREATE TRIGGER immutable_chat_sketch BEFORE UPDATE OR DELETE ON chat_sketches
        FOR EACH ROW EXECUTE FUNCTION immutable_architecture_record();
    """)


def downgrade() -> None:
    op.execute("DROP TABLE chat_sketches")
