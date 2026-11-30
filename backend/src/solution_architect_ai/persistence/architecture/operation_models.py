from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.persistence.models import Base


class ArchitectureOperationRow(Base):
    __tablename__: str = "architecture_operations"
    __table_args__: tuple[ForeignKeyConstraint, ...] = (
        ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    repository_id: Mapped[UUID] = mapped_column(ForeignKey("workspace_repositories.repository_id"))
    branch_ref: Mapped[str]
    command_kind: Mapped[str]
    request_digest: Mapped[str]
    payload_digest: Mapped[str]
    intent_json: Mapped[str]
    selected_draft_digest: Mapped[str | None]
    draft_version: Mapped[int | None]
    inputs_ready: Mapped[bool]
    frozen_json: Mapped[str | None]
    commit_bytes: Mapped[bytes | None]
    planned_sha: Mapped[str | None]
    published_model_digest: Mapped[str | None]
    stage: Mapped[str]
    outcome: Mapped[str]
    recovery_status: Mapped[str]
    value_json: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
