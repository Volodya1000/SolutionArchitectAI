from typing import Final

from alembic import op

revision: Final[str] = "0014_operation_journal"
down_revision: Final[str] = "0013_immutable_draft_history"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE tasks ADD COLUMN published_draft_version integer,
                          ADD COLUMN published_head text;
        CREATE TABLE architecture_operations (
            workspace_id uuid NOT NULL REFERENCES workspaces(id),
            operation_id uuid NOT NULL, task_id uuid NOT NULL REFERENCES tasks(id),
            repository_id uuid NOT NULL REFERENCES workspace_repositories(repository_id),
            branch_ref text NOT NULL, command_kind text NOT NULL,
            request_digest text NOT NULL, payload_digest text NOT NULL, intent_json text NOT NULL,
            selected_draft_digest text, draft_version integer, inputs_ready boolean NOT NULL DEFAULT false,
            frozen_json text, commit_bytes bytea, planned_sha text, published_model_digest text,
            stage text NOT NULL CHECK (stage IN ('prepared','git_prepared','git_published','completed')),
            outcome text NOT NULL CHECK (outcome IN ('pending','succeeded','conflict','rejected')),
            recovery_status text NOT NULL, value_json text NOT NULL, created_at timestamptz NOT NULL,
            PRIMARY KEY (workspace_id, operation_id),
            FOREIGN KEY (task_id,draft_version) REFERENCES architecture_draft_revisions(task_id,version),
            CHECK (command_kind <> 'publish_draft' OR NOT inputs_ready OR
                   (frozen_json IS NOT NULL AND commit_bytes IS NOT NULL AND planned_sha IS NOT NULL))
        );
        CREATE INDEX ix_architecture_operations_task_id ON architecture_operations(task_id);
        CREATE UNIQUE INDEX uq_architecture_active_branch ON architecture_operations(repository_id,branch_ref)
            WHERE stage <> 'completed';
        CREATE FUNCTION protect_architecture_operation() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                RAISE EXCEPTION 'operation history is immutable' USING ERRCODE = '23514';
            END IF;
            IF ROW(NEW.workspace_id,NEW.operation_id,NEW.task_id,NEW.repository_id,NEW.branch_ref,
                   NEW.command_kind,NEW.request_digest,NEW.payload_digest,NEW.intent_json,
                   NEW.selected_draft_digest,NEW.draft_version,NEW.created_at)
               IS DISTINCT FROM
               ROW(OLD.workspace_id,OLD.operation_id,OLD.task_id,OLD.repository_id,OLD.branch_ref,
                   OLD.command_kind,OLD.request_digest,OLD.payload_digest,OLD.intent_json,
                   OLD.selected_draft_digest,OLD.draft_version,OLD.created_at)
               OR (OLD.inputs_ready AND ROW(NEW.inputs_ready,NEW.frozen_json,NEW.commit_bytes,
                    NEW.planned_sha,NEW.published_model_digest) IS DISTINCT FROM
                    ROW(OLD.inputs_ready,OLD.frozen_json,OLD.commit_bytes,OLD.planned_sha,OLD.published_model_digest))
               OR (OLD.stage = 'completed' AND NEW IS DISTINCT FROM OLD)
            THEN RAISE EXCEPTION 'operation intent and frozen inputs are immutable' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END $$;
        CREATE TRIGGER immutable_operation BEFORE UPDATE OR DELETE ON architecture_operations
            FOR EACH ROW EXECUTE FUNCTION protect_architecture_operation();
    """)


def downgrade() -> None:
    op.execute("""
        DROP TABLE architecture_operations;
        DROP FUNCTION protect_architecture_operation();
        ALTER TABLE tasks DROP COLUMN published_head, DROP COLUMN published_draft_version;
    """)
