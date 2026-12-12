from uuid import UUID

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from solution_architect_ai.persistence.models import Base


class EvidenceFailureRow(Base):
    __tablename__: str = "extraction_evidence_failures"
    __table_args__: tuple[UniqueConstraint, ...] = (UniqueConstraint("run_id", "requests"),)
    id: Mapped[UUID] = mapped_column(primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("requirements_extractions.id"), index=True)
    requests: Mapped[int]
    snapshot_json: Mapped[str]
