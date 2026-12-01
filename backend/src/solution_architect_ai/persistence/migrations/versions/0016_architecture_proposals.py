from typing import Final

from alembic import op

revision: Final[str] = "0016_architecture_proposals"
down_revision: Final[str] = "0015_chat_diagrams"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE architecture_proposals (
            id uuid PRIMARY KEY REFERENCES messages(id),
            workspace_id uuid NOT NULL REFERENCES workspaces(id),
            task_id uuid NOT NULL REFERENCES tasks(id), chat_id uuid NOT NULL REFERENCES chats(id),
            parent_id uuid REFERENCES architecture_proposals(id),
            command_json text NOT NULL, base_json text NOT NULL, pins_json text NOT NULL,
            context_json text NOT NULL, profile_json text NOT NULL,
            deadline timestamptz NOT NULL, view_json text NOT NULL, state text NOT NULL,
            candidate_json text, response_json text
        );
        CREATE INDEX ix_architecture_proposals_task_id ON architecture_proposals(task_id);
        CREATE INDEX ix_architecture_proposals_workspace_id ON architecture_proposals(workspace_id);
        CREATE INDEX ix_architecture_proposals_state ON architecture_proposals(state);
        CREATE TABLE architecture_proposal_commands (
            workspace_id uuid NOT NULL REFERENCES workspaces(id), operation_id uuid NOT NULL,
            proposal_id uuid NOT NULL REFERENCES architecture_proposals(id), action text NOT NULL,
            payload_digest text NOT NULL, receipt_json text NOT NULL,
            PRIMARY KEY(workspace_id, operation_id), UNIQUE(workspace_id, operation_id)
        );
        CREATE TRIGGER immutable_proposal_command BEFORE UPDATE OR DELETE ON architecture_proposal_commands
            FOR EACH ROW EXECUTE FUNCTION immutable_architecture_record();
        CREATE FUNCTION protect_proposal_input() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.id IS DISTINCT FROM NEW.id OR OLD.workspace_id IS DISTINCT FROM NEW.workspace_id
               OR OLD.task_id IS DISTINCT FROM NEW.task_id OR OLD.chat_id IS DISTINCT FROM NEW.chat_id
               OR OLD.parent_id IS DISTINCT FROM NEW.parent_id OR OLD.command_json IS DISTINCT FROM NEW.command_json
               OR OLD.base_json IS DISTINCT FROM NEW.base_json OR OLD.pins_json IS DISTINCT FROM NEW.pins_json
               OR OLD.context_json IS DISTINCT FROM NEW.context_json OR OLD.profile_json IS DISTINCT FROM NEW.profile_json
               OR OLD.deadline IS DISTINCT FROM NEW.deadline
               OR (OLD.state <> 'running' AND (OLD.candidate_json IS DISTINCT FROM NEW.candidate_json
                   OR OLD.response_json IS DISTINCT FROM NEW.response_json
                   OR (OLD.view_json::jsonb - ARRAY['status', 'actions', 'reason', 'accepted_version',
                       'accepted_digest', 'diagnostics', 'decision_actor_id', 'decision_actor_name', 'decided_at']) IS DISTINCT FROM
                      (NEW.view_json::jsonb - ARRAY['status', 'actions', 'reason', 'accepted_version',
                       'accepted_digest', 'diagnostics', 'decision_actor_id', 'decision_actor_name', 'decided_at']))) THEN
                RAISE EXCEPTION 'immutable proposal input or result';
            END IF;
            RETURN NEW;
        END; $$;
        CREATE TRIGGER immutable_proposal_input BEFORE UPDATE ON architecture_proposals
            FOR EACH ROW EXECUTE FUNCTION protect_proposal_input();
    """)


def downgrade() -> None:
    op.execute(
        "DROP TABLE architecture_proposal_commands; DROP TABLE architecture_proposals; DROP FUNCTION protect_proposal_input()"
    )
