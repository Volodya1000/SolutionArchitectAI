from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.persistence.models import Base


class RequirementRefinementRow(Base):
    __tablename__: str = "requirement_refinements"
    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("task_id", "run_id", "requirement_id", "revision"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True)
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"))
    run_id: Mapped[UUID] = mapped_column(ForeignKey("requirements_extractions.id"))
    requirement_id: Mapped[UUID]
    revision: Mapped[int]
    snapshot_json: Mapped[str]


class RequirementRefinementReviewRow(Base):
    __tablename__: str = "requirement_refinement_reviews"
    chat_id: Mapped[UUID] = mapped_column(ForeignKey("discussions.chat_id"), primary_key=True)
    version: Mapped[int] = mapped_column(primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(unique=True)
    digest: Mapped[str]
    event_json: Mapped[str]
