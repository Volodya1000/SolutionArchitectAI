from typing import Final
from uuid import UUID, uuid4

import sqlalchemy as sa
from alembic import op
from alembic.config import Config

revision: Final[str] = "0011_workspace_scope"
down_revision: Final[str] = "0010_architecture_drafts"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def upgrade() -> None:
    config: Config | None = op.get_context().config
    workspace_id: object = None if config is None else config.attributes.get("workspace_id")
    if not isinstance(workspace_id, UUID):
        raise ValueError("Workspace backfill requires an explicit server workspace_id UUID")
    repository_id: UUID = uuid4()
    op.create_table(
        "workspaces",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("title", sa.Text(), nullable=False),
    )
    op.create_table(
        "workspace_repositories",
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("repository_id", sa.Uuid(), nullable=False, unique=True),
        sa.Column("object_format", sa.Text(), nullable=False),
        sa.Column("provisioning_state", sa.Text(), nullable=False),
        sa.CheckConstraint("object_format = 'sha1'"),
    )
    op.execute(
        sa.text("INSERT INTO workspaces VALUES (:workspace,'Local Workspace')").bindparams(
            workspace=workspace_id
        )
    )
    op.execute(
        sa.text(
            "INSERT INTO workspace_repositories VALUES (:workspace,:repository,'sha1','uninitialized')"
        ).bindparams(workspace=workspace_id, repository=repository_id)
    )
    op.add_column("projects", sa.Column("workspace_id", sa.Uuid()))
    op.execute(
        sa.text("UPDATE projects SET workspace_id=:workspace").bindparams(workspace=workspace_id)
    )
    op.alter_column("projects", "workspace_id", nullable=False)
    op.create_foreign_key(
        "fk_projects_workspace", "projects", "workspaces", ["workspace_id"], ["id"]
    )
    add_task_binding(repository_id)
    protect_scope()


def add_task_binding(repository_id: UUID) -> None:
    op.add_column("tasks", sa.Column("repository_id", sa.Uuid()))
    op.execute(
        sa.text("UPDATE tasks SET repository_id=:repository").bindparams(repository=repository_id)
    )
    op.alter_column("tasks", "repository_id", nullable=False)
    op.create_foreign_key(
        "fk_tasks_repository",
        "tasks",
        "workspace_repositories",
        ["repository_id"],
        ["repository_id"],
    )
    op.add_column("tasks", sa.Column("branch_ref", sa.Text(), nullable=True, unique=True))
    op.add_column("tasks", sa.Column("base_main_sha", sa.Text(), nullable=True))
    op.add_column("tasks", sa.Column("head_sha", sa.Text(), nullable=True))
    op.add_column(
        "tasks", sa.Column("git_state", sa.Text(), server_default="uninitialized", nullable=False)
    )
    op.add_column("tasks", sa.Column("creation_operation_id", sa.Uuid(), nullable=True))
    op.add_column(
        "tasks",
        sa.Column(
            "creation_workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), nullable=True
        ),
    )
    op.create_unique_constraint(
        "uq_task_creation_workspace_operation",
        "tasks",
        ["creation_workspace_id", "creation_operation_id"],
    )
    op.create_check_constraint(
        "ck_tasks_git_state",
        "tasks",
        "git_state IN ('uninitialized','initializing','ready','reconciliation_required')",
    )
    op.create_check_constraint(
        "ck_tasks_ready_head",
        "tasks",
        "git_state <> 'ready' OR (head_sha IS NOT NULL AND base_main_sha IS NOT NULL AND branch_ref IS NOT NULL)",
    )
    op.create_check_constraint(
        "ck_tasks_sha",
        "tasks",
        "(head_sha IS NULL OR head_sha ~ '^[0-9a-f]{40}$') AND (base_main_sha IS NULL OR base_main_sha ~ '^[0-9a-f]{40}$')",
    )
    op.create_check_constraint(
        "ck_tasks_branch",
        "tasks",
        "branch_ref IS NULL OR branch_ref = 'refs/heads/task/' || id::text",
    )


def protect_scope() -> None:
    op.execute("""
        CREATE FUNCTION preserve_architecture_scope() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_TABLE_NAME = 'projects' THEN
            IF NEW.workspace_id IS DISTINCT FROM OLD.workspace_id THEN
              RAISE EXCEPTION 'Project Workspace is immutable' USING ERRCODE = '23514';
            END IF;
          ELSIF TG_TABLE_NAME = 'tasks' THEN
            IF NEW.project_id IS DISTINCT FROM OLD.project_id OR NEW.repository_id IS DISTINCT FROM OLD.repository_id
               OR (OLD.branch_ref IS NOT NULL AND NEW.branch_ref IS DISTINCT FROM OLD.branch_ref) THEN
              RAISE EXCEPTION 'Task scope is immutable' USING ERRCODE = '23514';
            END IF;
          ELSIF TG_TABLE_NAME = 'workspace_repositories' THEN
            IF NEW.workspace_id IS DISTINCT FROM OLD.workspace_id OR NEW.repository_id IS DISTINCT FROM OLD.repository_id THEN
              RAISE EXCEPTION 'Repository binding is immutable' USING ERRCODE = '23514';
            END IF;
          END IF;
          RETURN NEW;
        END $$
    """)
    table: str
    for table in ("projects", "tasks", "workspace_repositories"):
        op.execute(
            f"CREATE TRIGGER preserve_scope BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION preserve_architecture_scope()"
        )


def downgrade() -> None:
    table: str
    for table in ("tasks", "projects", "workspace_repositories"):
        op.execute(f"DROP TRIGGER preserve_scope ON {table}")
    op.execute("DROP FUNCTION preserve_architecture_scope()")
    constraint: str
    for constraint in (
        "ck_tasks_branch",
        "ck_tasks_sha",
        "ck_tasks_ready_head",
        "ck_tasks_git_state",
        "fk_tasks_repository",
    ):
        op.drop_constraint(constraint, "tasks")
    column: str
    for column in (
        "creation_operation_id",
        "creation_workspace_id",
        "git_state",
        "head_sha",
        "base_main_sha",
        "branch_ref",
        "repository_id",
    ):
        op.drop_column("tasks", column)
    op.drop_column("projects", "workspace_id")
    op.drop_table("workspace_repositories")
    op.drop_table("workspaces")
