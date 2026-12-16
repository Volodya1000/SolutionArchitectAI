from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.persistence.models import Base


class BrdAddendumRow(Base):
    __tablename__: str = "brd_addendums"
    __table_args__: tuple[UniqueConstraint, ...] = (UniqueConstraint("task_id", "operation_id"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), index=True)
    operation_id: Mapped[UUID]
    source_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_versions.version_id"), index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    payload_digest: Mapped[str] = mapped_column(String(64))
    installed: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    snapshot_json: Mapped[str]
