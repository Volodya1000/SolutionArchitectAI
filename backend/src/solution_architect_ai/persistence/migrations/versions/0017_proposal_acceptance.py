"""Allow decision audit metadata while retaining the immutable reviewed result."""

from typing import Final

from alembic import op

revision: Final[str] = "0017_proposal_acceptance"
down_revision: Final[str] = "0016_architecture_proposals"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def protect_proposal_input(metadata: str) -> None:
    op.execute(f"""
        CREATE OR REPLACE FUNCTION protect_proposal_input() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.id IS DISTINCT FROM NEW.id OR OLD.workspace_id IS DISTINCT FROM NEW.workspace_id
               OR OLD.task_id IS DISTINCT FROM NEW.task_id OR OLD.chat_id IS DISTINCT FROM NEW.chat_id
               OR OLD.parent_id IS DISTINCT FROM NEW.parent_id OR OLD.command_json IS DISTINCT FROM NEW.command_json
               OR OLD.base_json IS DISTINCT FROM NEW.base_json OR OLD.pins_json IS DISTINCT FROM NEW.pins_json
               OR OLD.context_json IS DISTINCT FROM NEW.context_json OR OLD.profile_json IS DISTINCT FROM NEW.profile_json
               OR OLD.deadline IS DISTINCT FROM NEW.deadline
               OR (OLD.state <> 'running' AND (OLD.candidate_json IS DISTINCT FROM NEW.candidate_json
                   OR OLD.response_json IS DISTINCT FROM NEW.response_json
                   OR (OLD.view_json::jsonb - ARRAY[{metadata}]) IS DISTINCT FROM
                      (NEW.view_json::jsonb - ARRAY[{metadata}]))) THEN
                RAISE EXCEPTION 'immutable proposal input or result';
            END IF;
            RETURN NEW;
        END; $$;
    """)


def upgrade() -> None:
    protect_proposal_input(
        "'status', 'actions', 'reason', 'accepted_version', 'accepted_digest', 'diagnostics', "
        "'decision_actor_id', 'decision_actor_name', 'decided_at', 'stale_base'"
    )


def downgrade() -> None:
    protect_proposal_input(
        "'status', 'actions', 'reason', 'accepted_version', 'accepted_digest', 'diagnostics', "
        "'decision_actor_id', 'decision_actor_name', 'decided_at'"
    )
