"""Allow server-generated titles on new refs, retaining immutable task ownership."""

from typing import Final

from alembic import op

revision: Final[str] = "0033_task_branch_names"
down_revision: Final[str] = "0032_mitigation_reviews"
branch_labels: Final[None] = None
depends_on: Final[None] = None

_LEGACY: Final[str] = "branch_ref IS NULL OR branch_ref = 'refs/heads/task/' || id::text"


def upgrade() -> None:
    op.drop_constraint("ck_tasks_branch", "tasks", type_="check")
    op.create_check_constraint(
        "ck_tasks_branch",
        "tasks",
        _LEGACY
        + " OR branch_ref ~ ('^refs/heads/task/[a-z0-9]([a-z0-9-]{0,46}[a-z0-9])?-'"
        + " || id::text || '$')",
    )


def downgrade() -> None:
    # Never rename Git refs or rewrite existing journal entries. PostgreSQL refuses
    # the downgrade transactionally if a named branch already depends on this schema.
    op.drop_constraint("ck_tasks_branch", "tasks", type_="check")
    op.create_check_constraint("ck_tasks_branch", "tasks", _LEGACY)
