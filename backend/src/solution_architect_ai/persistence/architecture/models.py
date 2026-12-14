from datetime import datetime
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, LargeBinary, Text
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
    base_head: Mapped[str | None]


class RequirementRevisionRow(Base):
    __tablename__: str = "architecture_requirement_revisions"
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    requirement_id: Mapped[UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    content_digest: Mapped[str]
    canonical_content: Mapped[str] = mapped_column(Text)


class RuleRevisionRow(Base):
    __tablename__: str = "architecture_rule_revisions"
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    rule_id: Mapped[UUID] = mapped_column(primary_key=True)
    revision: Mapped[int] = mapped_column(primary_key=True)
    content_digest: Mapped[str]
    canonical_content: Mapped[str] = mapped_column(Text)


class AnalysisBindingRow(Base):
    __tablename__: str = "architecture_analysis_bindings"
    __table_args__: tuple[ForeignKeyConstraint, ...] = (
        ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )
    task_id: Mapped[UUID] = mapped_column(primary_key=True)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("requirements_extractions.id"), primary_key=True
    )
    cycle: Mapped[int] = mapped_column(primary_key=True)
    resume_version: Mapped[int]
    draft_version: Mapped[int]
    input_digest: Mapped[str]


class AnalysisImportRow(Base):
    __tablename__: str = "architecture_analysis_imports"
    __table_args__: tuple[ForeignKeyConstraint, ...] = (
        ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    task_id: Mapped[UUID]
    payload_digest: Mapped[str]
    draft_version: Mapped[int]


class CatalogImportRow(Base):
    __tablename__: str = "architecture_catalog_imports"
    __table_args__: tuple[ForeignKeyConstraint, ...] = (
        ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    task_id: Mapped[UUID]
    payload_digest: Mapped[str]
    draft_version: Mapped[int]


class AnalysisRequirementMappingRow(Base):
    __tablename__: str = "architecture_analysis_requirement_mapping"
    __table_args__: tuple[ForeignKeyConstraint, ...] = (
        ForeignKeyConstraint(
            ["workspace_id", "requirement_id", "revision"],
            [
                "architecture_requirement_revisions.workspace_id",
                "architecture_requirement_revisions.requirement_id",
                "architecture_requirement_revisions.revision",
            ],
        ),
    )
    task_id: Mapped[UUID] = mapped_column(ForeignKey("tasks.id"), primary_key=True)
    run_id: Mapped[UUID] = mapped_column(
        ForeignKey("requirements_extractions.id"), primary_key=True
    )
    cycle: Mapped[int] = mapped_column(primary_key=True)
    resume_version: Mapped[int] = mapped_column(primary_key=True)
    requirement_id: Mapped[UUID] = mapped_column(primary_key=True)
    workspace_id: Mapped[UUID]
    revision: Mapped[int]


class SourceReservationRow(Base):
    __tablename__: str = "architecture_source_reservations"
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_versions.version_id"),
        ForeignKey("parsed_documents.version_id"),
        primary_key=True,
    )
    repository_id: Mapped[UUID] = mapped_column(ForeignKey("workspace_repositories.repository_id"))


class SourcePublicationPinRow(Base):
    __tablename__: str = "architecture_source_pins"
    repository_id: Mapped[UUID] = mapped_column(
        ForeignKey("workspace_repositories.repository_id"), primary_key=True
    )
    commit_sha: Mapped[str] = mapped_column(primary_key=True)
    version_id: Mapped[UUID] = mapped_column(
        ForeignKey("document_versions.version_id"),
        ForeignKey("parsed_documents.version_id"),
        primary_key=True,
    )


class CheckRow(Base):
    __tablename__: str = "architecture_check_records"
    __table_args__: tuple[ForeignKeyConstraint, ...] = (
        ForeignKeyConstraint(
            ["task_id", "draft_version"],
            ["architecture_draft_revisions.task_id", "architecture_draft_revisions.version"],
        ),
    )
    task_id: Mapped[UUID] = mapped_column(primary_key=True)
    operation_id: Mapped[UUID] = mapped_column(primary_key=True)
    draft_version: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report_json: Mapped[str] = mapped_column(Text)
    report_digest: Mapped[str]
