from dataclasses import dataclass, field
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.architecture_dto import ArchitectureDTO
from solution_architect_ai.application.models.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
)
from solution_architect_ai.application.models.extraction_models import ExtractionView
from solution_architect_ai.application.models.publication_models import PublicationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    RequirementCoverage,
    RuleException,
    RuleFormalization,
    SourcePin,
)
from solution_architect_ai.domain.requirements import RequirementCategory


class ImportAnalysis(ArchitectureDTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=0)]
    run_id: UUID
    expected_cycle: Annotated[int, Field(ge=0)]
    expected_resume_version: Annotated[int, Field(ge=0)]


@dataclass(frozen=True)
class RequirementInput:
    id: UUID
    code: str | None
    category: RequirementCategory
    original_text: str
    normalized_text: str
    status: str
    evidence: tuple[SourcePin, ...] = ()
    coverage: RequirementCoverage = field(default_factory=RequirementCoverage)

    def at_revision(self, revision: int) -> Requirement:
        return Requirement(
            self.id,
            revision,
            self.code,
            self.category,
            self.original_text,
            self.normalized_text,
            self.status,
            self.evidence,
            self.coverage,
        )


@dataclass(frozen=True)
class RuleInput:
    id: UUID
    code: str | None
    text: str
    summary: str
    mandatory: bool
    exceptions: tuple[RuleException, ...] = ()
    evidence: tuple[SourcePin, ...] = ()
    formalization: RuleFormalization = field(default_factory=RuleFormalization)

    def at_revision(self, revision: int) -> ArchitectureRule:
        return ArchitectureRule(
            self.id,
            revision,
            self.code,
            self.text,
            self.summary,
            self.mandatory,
            self.exceptions,
            self.evidence,
            self.formalization,
        )


@dataclass(frozen=True)
class AnalysisSnapshotInput:
    extraction: ExtractionView
    clarification: ClarificationView
    sources: tuple[SourcePin, ...]
    input_digest: str
    question_history: tuple[ClarificationQuestion, ...] = ()


class RevisionEnvelope(ArchitectureDTO):
    kind: Literal["draft"] = "draft"
    task_id: UUID
    draft_version: int
    model_digest: str
    analysis_id: UUID
    cycle: int
    artifact_version: Literal["1"] = "1"


class AnalysisArtifactView(ArchitectureDTO):
    artifact: Literal["A-01", "A-06", "A-07"]
    revision: RevisionEnvelope
    model: ArchitectureModel
    publications: tuple[PublicationResult, ...] = ()
