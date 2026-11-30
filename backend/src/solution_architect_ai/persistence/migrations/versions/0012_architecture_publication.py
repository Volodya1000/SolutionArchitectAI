from typing import Final

import sqlalchemy as sa
from alembic import op

revision: Final[str] = "0012_architecture_publication"
down_revision: Final[str] = "0011_workspace_scope"
branch_labels: Final[None] = None
depends_on: Final[None] = None


def create_registry() -> None:
    table: str
    identity: str
    for table, identity in (
        ("architecture_requirement_revisions", "requirement_id"),
        ("architecture_rule_revisions", "rule_id"),
    ):
        op.create_table(
            table,
            sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), primary_key=True),
            sa.Column(identity, sa.Uuid(), primary_key=True),
            sa.Column("revision", sa.Integer(), primary_key=True),
            sa.Column("content_digest", sa.Text(), nullable=False),
            sa.Column("canonical_content", sa.Text(), nullable=False),
            sa.CheckConstraint("revision > 0"),
            sa.CheckConstraint("content_digest ~ '^[0-9a-f]{64}$'"),
        )


def create_analysis_bindings() -> None:
    op.create_table(
        "architecture_analysis_bindings",
        sa.Column("task_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("requirements_extractions.id"), primary_key=True
        ),
        sa.Column("cycle", sa.Integer(), primary_key=True),
        sa.Column("resume_version", sa.Integer(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.Column("input_digest", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )
    op.create_table(
        "architecture_analysis_imports",
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), primary_key=True),
        sa.Column("task_id", sa.Uuid(), nullable=False),
        sa.Column("payload_digest", sa.Text(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )
    op.create_table(
        "architecture_analysis_requirement_mapping",
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("tasks.id"), primary_key=True),
        sa.Column(
            "run_id", sa.Uuid(), sa.ForeignKey("requirements_extractions.id"), primary_key=True
        ),
        sa.Column("cycle", sa.Integer(), primary_key=True),
        sa.Column("resume_version", sa.Integer(), primary_key=True),
        sa.Column("requirement_id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["workspace_id", "requirement_id", "revision"],
            [
                "architecture_requirement_revisions.workspace_id",
                "architecture_requirement_revisions.requirement_id",
                "architecture_requirement_revisions.revision",
            ],
        ),
    )


def create_source_retention() -> None:
    op.create_table(
        "architecture_source_reservations",
        sa.Column("workspace_id", sa.Uuid(), sa.ForeignKey("workspaces.id"), primary_key=True),
        sa.Column("operation_id", sa.Uuid(), primary_key=True),
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("document_versions.version_id"),
            sa.ForeignKey("parsed_documents.version_id"),
            primary_key=True,
        ),
        sa.Column(
            "repository_id",
            sa.Uuid(),
            sa.ForeignKey("workspace_repositories.repository_id"),
            nullable=False,
        ),
    )
    op.create_table(
        "architecture_source_pins",
        sa.Column(
            "repository_id",
            sa.Uuid(),
            sa.ForeignKey("workspace_repositories.repository_id"),
            primary_key=True,
        ),
        sa.Column("commit_sha", sa.Text(), primary_key=True),
        sa.Column(
            "version_id",
            sa.Uuid(),
            sa.ForeignKey("document_versions.version_id"),
            sa.ForeignKey("parsed_documents.version_id"),
            primary_key=True,
        ),
        sa.CheckConstraint("commit_sha ~ '^[0-9a-f]{40}$'"),
    )
    op.execute("""
        CREATE FUNCTION protect_architecture_sources() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF EXISTS (SELECT 1 FROM architecture_source_reservations WHERE version_id=OLD.version_id)
             OR EXISTS (SELECT 1 FROM architecture_source_pins WHERE version_id=OLD.version_id) THEN
            RAISE EXCEPTION 'Architecture source is retained' USING ERRCODE='23503';
          END IF;
          IF TG_OP='DELETE' THEN RETURN OLD; END IF;
          RETURN NEW;
        END $$
    """)
    table: str
    for table in ("document_versions", "parsed_documents", "document_fragments"):
        op.execute(
            f"CREATE TRIGGER protect_architecture_source BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION protect_architecture_sources()"
        )


def upgrade() -> None:
    op.add_column("architecture_draft_revisions", sa.Column("base_head", sa.Text(), nullable=True))
    create_registry()
    create_analysis_bindings()
    create_source_retention()
    op.execute("""
        CREATE FUNCTION immutable_architecture_record() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Architecture history is immutable' USING ERRCODE='23514'; END $$
    """)
    table: str
    for table in (
        "architecture_requirement_revisions",
        "architecture_rule_revisions",
        "architecture_analysis_bindings",
        "architecture_analysis_imports",
        "architecture_analysis_requirement_mapping",
        "architecture_source_pins",
    ):
        op.execute(
            f"CREATE TRIGGER immutable_history BEFORE UPDATE OR DELETE ON {table} FOR EACH ROW EXECUTE FUNCTION immutable_architecture_record()"
        )


def downgrade() -> None:
    table: str
    for table in ("document_versions", "parsed_documents", "document_fragments"):
        op.execute(f"DROP TRIGGER protect_architecture_source ON {table}")
    op.execute("DROP FUNCTION protect_architecture_sources()")
    for table in (
        "architecture_source_pins",
        "architecture_source_reservations",
        "architecture_analysis_requirement_mapping",
        "architecture_analysis_imports",
        "architecture_analysis_bindings",
        "architecture_rule_revisions",
        "architecture_requirement_revisions",
    ):
        op.drop_table(table)
    op.execute("DROP FUNCTION immutable_architecture_record()")
    op.drop_column("architecture_draft_revisions", "base_head")
