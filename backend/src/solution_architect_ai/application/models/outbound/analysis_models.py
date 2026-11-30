from dataclasses import dataclass, field
from uuid import UUID

from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    RequirementCoverage,
    RuleException,
    RuleFormalization,
    SourcePin,
)
from solution_architect_ai.domain.requirements import RequirementCategory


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
