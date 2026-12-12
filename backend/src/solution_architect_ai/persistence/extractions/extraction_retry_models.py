from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.persistence.models import Base, now


class ExtractionRetryRow(Base):
    __tablename__: str = "extraction_retry_operations"
    __table_args__: tuple[UniqueConstraint | CheckConstraint, ...] = (
        UniqueConstraint("run_id", "retry_number"),
        CheckConstraint("retry_number BETWEEN 1 AND 2"),
    )
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("requirements_extractions.id"), index=True)
    retry_number: Mapped[int]
    digest: Mapped[str]
    previous_snapshot_json: Mapped[str]
    receipt_json: Mapped[str]
    source_correction_json: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
