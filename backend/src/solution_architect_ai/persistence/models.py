from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, false
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from solution_architect_ai.domain.discussions import DiscussionState
from solution_architect_ai.domain.runs import RunStatus


def now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class WorkspaceRow(Base):
    __tablename__: str = "workspaces"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    title: Mapped[str]


class WorkspaceRepositoryRow(Base):
    __tablename__: str = "workspace_repositories"
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    repository_id: Mapped[UUID] = mapped_column(unique=True)
    object_format: Mapped[str] = mapped_column(default="sha1")
    provisioning_state: Mapped[str] = mapped_column(default="uninitialized")


class ProjectRow(Base):
    __tablename__: str = "projects"
    id: Mapped[UUID] = mapped_column(primary_key=True)
    title: Mapped[str]
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"))


class TaskRow(Base):
    __tablename__: str = "tasks"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("creation_workspace_id", "creation_operation_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    project_id: Mapped[UUID] = mapped_column(ForeignKey("projects.id"))
    title: Mapped[str]
    repository_id: Mapped[UUID] = mapped_column(ForeignKey("workspace_repositories.repository_id"))
    branch_ref: Mapped[str | None] = mapped_column(unique=True)
    base_main_sha: Mapped[str | None]
    head_sha: Mapped[str | None]
    published_draft_version: Mapped[int | None]
    published_head: Mapped[str | None]
    git_state: Mapped[str] = mapped_column(default="uninitialized")
    creation_workspace_id: Mapped[UUID | None] = mapped_column(ForeignKey("workspaces.id"))
    creation_operation_id: Mapped[UUID | None]


class ChatRow(Base):
    __tablename__: str = "chats"
    __table_args__: tuple[CheckConstraint, ...] = (
        CheckConstraint("state IN ('open', 'closed')", name="ck_chats_state"),
        CheckConstraint("state_revision >= 0", name="ck_chats_state_revision"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"))
    title: Mapped[str] = mapped_column(String(120))
    pinned: Mapped[bool] = mapped_column(default=False)
    title_generation_status: Mapped[str | None]
    title_revision: Mapped[int] = mapped_column(default=0)
    state: Mapped[str] = mapped_column(default=DiscussionState.OPEN.value, server_default="open")
    state_revision: Mapped[int] = mapped_column(default=0, server_default="0")
    title_claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class DiscussionStateOperationRow(Base):
    __tablename__: str = "discussion_state_operations"
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id"), index=True)
    command_json: Mapped[str]
    result_json: Mapped[str]


class MessageRow(Base):
    __tablename__: str = "messages"
    __table_args__: tuple[UniqueConstraint, ...] = (UniqueConstraint("chat_id", "position"),)
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id"), index=True)
    role: Mapped[str]
    content: Mapped[str] = mapped_column(default="")
    position: Mapped[int]
    incomplete: Mapped[bool] = mapped_column(default=False)


class RunRow(Base):
    __tablename__: str = "runs"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("chat_id", "command_id"),
        UniqueConstraint("assistant_message_id", name="uq_runs_assistant_message_id"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("chats.id"), index=True)
    command_id: Mapped[UUID]
    payload_digest: Mapped[str]
    assistant_message_id: Mapped[UUID] = mapped_column(ForeignKey("messages.id"))
    status: Mapped[str] = mapped_column(default=RunStatus.QUEUED.value, index=True)
    sequence: Mapped[int] = mapped_column(default=0)
    incomplete: Mapped[bool] = mapped_column(default=True)
    error_code: Mapped[str | None]
    model: Mapped[str]
    source_check: Mapped[bool] = mapped_column(default=False, server_default=false())
    config_digest: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class PreferenceRow(Base):
    __tablename__: str = "preferences"
    id: Mapped[int] = mapped_column(primary_key=True)
    theme: Mapped[str] = mapped_column(default="system")
