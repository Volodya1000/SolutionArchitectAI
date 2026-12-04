"""Persist architect scope decisions without making model responses mutable."""

from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0018_proposal_applicability"
down_revision: Final[str] = "0017_proposal_acceptance"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def protect_input(*, applicability: bool) -> None:
    allowed: str = (
        "'status', 'actions', 'reason', 'accepted_version', 'accepted_digest', 'diagnostics', "
        "'decision_actor_id', 'decision_actor_name', 'decided_at', 'stale_base'"
    )
    review_changed: str = "FALSE"
    review_guard: str = ""
    if applicability:
        review_changed = (
            "OLD.applicability_json IS DISTINCT FROM NEW.applicability_json "
            "AND NEW.applicability_json IS NOT NULL "
            "AND OLD.state IN ('needs_input', 'ready') AND NEW.state IN ('needs_input', 'ready')"
        )
        review_guard = (
            "OR (OLD.applicability_json IS DISTINCT FROM NEW.applicability_json "
            "AND NOT review_changed)"
        )
    op.execute(f"""
        CREATE OR REPLACE FUNCTION protect_proposal_input() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE review_changed boolean := {review_changed};
                ignored_fields text[] := ARRAY[{allowed}];
        BEGIN
            IF review_changed THEN
                ignored_fields := ignored_fields || ARRAY['candidate_digest', 'review_digest',
                    'rationale', 'alternative', 'question', 'diff', 'affected_ids', 'affected_views',
                    'evidence', 'unknown_conditions', 'gap', 'dependent_decision', 'applicability_review_available'];
            END IF;
            IF OLD.id IS DISTINCT FROM NEW.id OR OLD.workspace_id IS DISTINCT FROM NEW.workspace_id
               OR OLD.task_id IS DISTINCT FROM NEW.task_id OR OLD.chat_id IS DISTINCT FROM NEW.chat_id
               OR OLD.parent_id IS DISTINCT FROM NEW.parent_id OR OLD.command_json IS DISTINCT FROM NEW.command_json
               OR OLD.base_json IS DISTINCT FROM NEW.base_json OR OLD.pins_json IS DISTINCT FROM NEW.pins_json
               OR OLD.context_json IS DISTINCT FROM NEW.context_json OR OLD.profile_json IS DISTINCT FROM NEW.profile_json
               OR OLD.deadline IS DISTINCT FROM NEW.deadline {review_guard}
               OR (OLD.state <> 'running' AND (OLD.response_json IS DISTINCT FROM NEW.response_json
                   OR (NOT review_changed AND OLD.candidate_json IS DISTINCT FROM NEW.candidate_json)
                   OR (OLD.view_json::jsonb - ignored_fields) IS DISTINCT FROM
                      (NEW.view_json::jsonb - ignored_fields))) THEN
                RAISE EXCEPTION 'immutable proposal input or result';
            END IF;
            RETURN NEW;
        END; $$;
    """)


def upgrade() -> None:
    op.add_column(
        "architecture_proposals", sa.Column("applicability_json", sa.Text(), nullable=True)
    )
    protect_input(applicability=True)


def downgrade() -> None:
    protect_input(applicability=False)
    op.drop_column("architecture_proposals", "applicability_json")
