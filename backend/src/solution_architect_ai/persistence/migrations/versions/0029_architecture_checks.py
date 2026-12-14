"""Append-only evidence for explicitly selected draft checks."""

from typing import Final

from alembic import op

revision: Final[str] = "0029_architecture_checks"
down_revision: Final[str] = "0028_evidence_recovery"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE architecture_check_records (
            task_id uuid NOT NULL,
            operation_id uuid NOT NULL,
            draft_version integer NOT NULL,
            created_at timestamptz NOT NULL,
            report_json text NOT NULL,
            report_digest text NOT NULL,
            PRIMARY KEY (task_id, operation_id),
            FOREIGN KEY (task_id, draft_version)
                REFERENCES architecture_draft_revisions(task_id, version)
        );
        CREATE TRIGGER immutable_architecture_check BEFORE UPDATE OR DELETE
            ON architecture_check_records FOR EACH ROW
            EXECUTE FUNCTION immutable_architecture_record();
    """)


def downgrade() -> None:
    op.execute("DROP TABLE architecture_check_records")
