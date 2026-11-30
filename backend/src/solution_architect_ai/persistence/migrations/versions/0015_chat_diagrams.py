from typing import Final

from alembic import op

revision: Final[str] = "0015_chat_diagrams"
down_revision: Final[str] = "0014_operation_journal"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE chat_diagrams (
            message_id uuid PRIMARY KEY REFERENCES messages(id),
            task_id uuid NOT NULL REFERENCES tasks(id),
            chat_id uuid NOT NULL REFERENCES chats(id), operation_id uuid NOT NULL,
            command_json text NOT NULL, result_json text NOT NULL, svg text NOT NULL,
            UNIQUE(chat_id, operation_id)
        );
        CREATE INDEX ix_chat_diagrams_task_id ON chat_diagrams(task_id);
        CREATE TRIGGER immutable_diagram BEFORE UPDATE OR DELETE ON chat_diagrams
            FOR EACH ROW EXECUTE FUNCTION immutable_architecture_record();
    """)


def downgrade() -> None:
    op.execute("DROP TABLE chat_diagrams")
