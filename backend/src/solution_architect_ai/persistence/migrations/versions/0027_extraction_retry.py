"""Bounded, immutable extraction retry receipts and the preceding failed snapshot."""

from typing import Final

from alembic import op

revision: Final[str] = "0027_extraction_retry"
down_revision: Final[str] = "0026_chat_sketches"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE extraction_retry_operations (
            task_id uuid NOT NULL REFERENCES tasks(id),
            operation_id uuid NOT NULL,
            run_id uuid NOT NULL REFERENCES requirements_extractions(id),
            retry_number integer NOT NULL CHECK (retry_number BETWEEN 1 AND 2),
            digest text NOT NULL,
            previous_snapshot_json text NOT NULL,
            receipt_json text NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (task_id, operation_id),
            UNIQUE (run_id, retry_number)
        );
        CREATE INDEX ix_extraction_retry_operations_run_id
            ON extraction_retry_operations(run_id);
        CREATE TRIGGER immutable_extraction_retry BEFORE UPDATE OR DELETE
            ON extraction_retry_operations FOR EACH ROW
            EXECUTE FUNCTION immutable_architecture_record();
    """)


def downgrade() -> None:
    op.execute("DROP TABLE extraction_retry_operations")
