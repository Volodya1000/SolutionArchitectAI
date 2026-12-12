"""Immutable failed citation attempts and audited source corrections."""

from typing import Final

from alembic import op

revision: Final[str] = "0028_evidence_recovery"
down_revision: Final[str] = "0027_extraction_retry"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE extraction_evidence_failures (
            id uuid PRIMARY KEY,
            run_id uuid NOT NULL REFERENCES requirements_extractions(id),
            requests integer NOT NULL CHECK (requests >= 0),
            snapshot_json text NOT NULL,
            UNIQUE (run_id, requests)
        );
        CREATE INDEX ix_extraction_evidence_failures_run_id
            ON extraction_evidence_failures(run_id);
        CREATE TRIGGER immutable_evidence_failure BEFORE UPDATE OR DELETE
            ON extraction_evidence_failures FOR EACH ROW
            EXECUTE FUNCTION immutable_architecture_record();
        ALTER TABLE extraction_retry_operations ADD COLUMN source_correction_json text;
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE extraction_retry_operations DROP COLUMN source_correction_json;
        DROP TABLE extraction_evidence_failures;
    """)
