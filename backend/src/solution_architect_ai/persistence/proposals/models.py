from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.persistence.models import Base


class ProposalRow(Base):
    __tablename__: str = "architecture_proposals"
    id: Mapped[UUID] = mapped_column(ForeignKey("messages.id"), primary_key=True)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), index=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id"))
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey("architecture_proposals.id"))
    command_json: Mapped[str]
    base_json: Mapped[str]
    pins_json: Mapped[str]
    context_json: Mapped[str]
    profile_json: Mapped[str]
    deadline: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    view_json: Mapped[str]
    state: Mapped[str] = mapped_column(index=True)
    candidate_json: Mapped[str | None]
    response_json: Mapped[str | None]
    applicability_json: Mapped[str | None]


class ProposalCommandRow(Base):
    __tablename__: str = "architecture_proposal_commands"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("workspace_id", "operation_id"),
    )
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    proposal_id: Mapped[UUID] = mapped_column(ForeignKey("architecture_proposals.id"))
    action: Mapped[str]
    payload_digest: Mapped[str]
    receipt_json: Mapped[str]
