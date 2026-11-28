from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, LargeBinary, Text
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.persistence.models import Base, now


class ArchitectureDraftRow(Base):
    __tablename__: str = "architecture_drafts"
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    version: Mapped[int] = mapped_column(default=0)


class ArchitectureRevisionRow(Base):
    __tablename__: str = "architecture_draft_revisions"
    task_id: Mapped[UUID] = mapped_column(
        ForeignKey("architecture_drafts.task_id"), primary_key=True
    )
    version: Mapped[int] = mapped_column(primary_key=True)
    last_valid_version: Mapped[int | None]
    raw_bytes: Mapped[bytes] = mapped_column(LargeBinary)
    canonical_json: Mapped[str | None] = mapped_column(Text)
    validation_json: Mapped[str] = mapped_column(Text)
    author_id: Mapped[UUID]
    author_name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
