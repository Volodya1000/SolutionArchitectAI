from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisAssumption,
    AnalysisRevision,
    AnalysisSourceVersion,
    ResolutionAudit,
    RevisionAudit,
)

type QuestionStatus = Literal["open", "answered", "assumed"]


class SourceVersion(ImmutableDTO):
    version_id: UUID
    sha256: Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")]


def normalize_versions(sources: list[SourceVersion]) -> list[SourceVersion]:
    if len({source.version_id for source in sources}) != len(sources):
        raise ValueError("Duplicate source versions")
    return sorted(sources, key=lambda source: str(source.version_id))


class AssumptionDetails(ImmutableDTO):
    responsible: Text
    verification_condition: Text
    consequences: Text
    mitigation: Text


class ClarificationQuestion(DTO):
    id: UUID
    gap_key: Text
    revision: int = 1
    text: Text
    basis: Text
    dependent_decision: Text
    blocking: bool
    requirement_ids: Annotated[list[UUID], Field(min_length=1)]
    sources: list[SourceRef]
    status: QuestionStatus = "open"
    previous_basis: str | None = None
    previous_sources: list[SourceRef] = Field(default_factory=list)
    mandatory_conflict: str | None = None
    mandatory_conflict_resolved: bool = False
    source_fingerprints: dict[str, str] = Field(default_factory=dict)
    requirement_fingerprints: dict[UUID, str] = Field(default_factory=dict)
    requirement_basis_fingerprints: dict[UUID, str] = Field(default_factory=dict)
    parent_question_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)

    @property
    def blocks_completion(self) -> bool:
        return (self.blocking and self.status == "open") or (
            self.mandatory_conflict is not None and not self.mandatory_conflict_resolved
        )


class AnswerClarification(DTO):
    operation_id: UUID
    expected_question_revision: Annotated[int, Field(ge=1)]
    source_versions: Annotated[list[SourceVersion], Field(max_length=20)]
    kind: Literal["answer", "assumption"]
    text: Text
    basis: Text
    assumption: AssumptionDetails | None = None
    scope: Text | None = Field(default=None, exclude_if=lambda value: value is None)
    open_remainder: Text | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def validate_assumption(self) -> AnswerClarification:
        self.source_versions = normalize_versions(self.source_versions)
        if (self.kind == "assumption") != (self.assumption is not None):
            raise ValueError("Assumption details are required only for an assumption")
        if (
            self.scope is not None or self.open_remainder is not None
        ) and self.kind != "assumption":
            raise ValueError("Only an assumption can have a limited scope")
        if self.open_remainder is not None and self.scope is None:
            raise ValueError("A partial assumption requires an explicit scope")
        return self


class ResumeRun(DTO):
    operation_id: UUID
    question_revisions: dict[UUID, int]
    source_versions: Annotated[list[SourceVersion], Field(max_length=20)]

    @model_validator(mode="after")
    def validate_versions(self) -> ResumeRun:
        self.source_versions = normalize_versions(self.source_versions)
        return self


class ResolveAssumption(DTO):
    operation_id: UUID
    expected_revision: Annotated[int, Field(ge=1)]
    resolution: Literal["confirm", "reject"]
    reason: Text


class NewRemainder(ImmutableDTO):
    kind: Literal["new"]
    text: Text


class RetainedRemainder(ImmutableDTO):
    kind: Literal["retain"]
    question_id: UUID
    expected_revision: Annotated[int, Field(ge=1)]
    text: Text


type RemainderAction = Annotated[NewRemainder | RetainedRemainder, Field(discriminator="kind")]


class RemainderContent(ImmutableDTO):
    # Historical proposals/commands keep their original serialization and create semantics.
    open_remainder: Text | None = None
    remainder: RemainderAction | None = Field(default=None, exclude_if=lambda value: value is None)

    @model_validator(mode="after")
    def consistent_remainder(self) -> RemainderContent:
        if self.open_remainder is not None and self.remainder is not None:
            raise ValueError("Choose one remainder action")
        return self


class ReplaceAssumption(RemainderContent):
    operation_id: UUID
    expected_revision: Annotated[int, Field(ge=1)]
    reason: Text
    text: Text
    basis: Text
    assumption: AssumptionDetails
    scope: Text


class AssumptionRevision(ImmutableDTO):
    revision: int
    text: str
    basis: str
    assumption: AssumptionDetails
    scope: str | None
    author_id: UUID
    author: str
    created_at: datetime
    reason: str | None = None
    residual_question_id: UUID | None = None


class DecisionResult(ImmutableDTO):
    operation_id: UUID
    run_id: UUID
    question_id: UUID
    question_revision: int
    decision_id: UUID
    kind: Literal["answer", "assumption"]
    text: str
    basis: str
    author_id: UUID
    author: str
    created_at: datetime
    requirement_ids: tuple[UUID, ...]
    source_versions: tuple[SourceVersion, ...] = Field(default_factory=tuple)
    assumption: AssumptionDetails | None = None
    risk_id: UUID | None = None
    resolution: Literal["pending", "confirmed", "rejected"] = "pending"
    resolution_reason: str | None = None
    revision: int = 1
    resolved_by: UUID | None = None
    resolved_author: str | None = None
    resolved_at: datetime | None = None
    scope: str | None = Field(default=None, exclude_if=lambda value: value is None)
    residual_question_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)
    previous_revisions: tuple[AssumptionRevision, ...] = Field(
        default=(), exclude_if=lambda value: not value
    )
    revision_author_id: UUID | None = Field(default=None, exclude_if=lambda value: value is None)
    revision_author: str | None = Field(default=None, exclude_if=lambda value: value is None)
    revised_at: datetime | None = Field(default=None, exclude_if=lambda value: value is None)
    revision_reason: str | None = Field(default=None, exclude_if=lambda value: value is None)

    def to_analysis_answer(self) -> AnalysisAnswer:
        return AnalysisAnswer(
            self.operation_id,
            self.run_id,
            self.question_id,
            self.question_revision,
            self.decision_id,
            self.kind,
            self.text,
            self.basis,
            self.author_id,
            self.author,
            self.created_at,
            self.requirement_ids,
            tuple(
                AnalysisSourceVersion(item.version_id, item.sha256) for item in self.source_versions
            ),
            AnalysisAssumption(
                self.assumption.responsible,
                self.assumption.verification_condition,
                self.assumption.consequences,
                self.assumption.mitigation,
            )
            if self.assumption is not None
            else None,
            self.risk_id,
            self.resolution,
            self.resolution_reason,
            self.revision,
            self.resolved_by,
            self.resolved_author,
            self.resolved_at,
            self.scope,
            self.residual_question_id,
            self.to_revision_audit(),
        )

    def to_revision_audit(self) -> RevisionAudit | None:
        values: tuple[UUID | str | datetime | None, ...] = (
            self.revision_author_id,
            self.revision_author,
            self.revised_at,
            self.revision_reason,
        )
        if all(value is None for value in values):
            return None
        if (
            self.revision_author_id is None
            or self.revision_author is None
            or self.revised_at is None
            or self.revision_reason is None
        ):
            raise ValueError("A revision requires a complete audit")
        return RevisionAudit(
            self.revision_author_id,
            self.revision_author,
            self.revised_at,
            self.revision_reason,
            tuple(
                AnalysisRevision(
                    r.revision,
                    r.text,
                    r.basis,
                    AnalysisAssumption(
                        r.assumption.responsible,
                        r.assumption.verification_condition,
                        r.assumption.consequences,
                        r.assumption.mitigation,
                    ),
                    r.scope,
                    r.author_id,
                    r.author,
                    r.created_at,
                    r.reason,
                    r.residual_question_id,
                )
                for r in self.previous_revisions
            ),
        )

    @model_validator(mode="after")
    def validate_state(self) -> DecisionResult:
        self.to_analysis_answer().validate_local()
        return self

    def resolve(
        self, status: Literal["confirmed", "rejected"], audit: ResolutionAudit
    ) -> DecisionResult:
        if self.kind != "assumption" or self.resolution != "pending":
            raise ValueError("Only a pending assumption can be resolved")
        return self.model_copy(
            update={
                "resolution": status,
                "resolution_reason": audit.reason,
                "revision": self.revision + 1,
                "resolved_by": audit.actor_id,
                "resolved_author": audit.author,
                "resolved_at": audit.at,
            }
        )

    def resolved_risk(self, risk: RiskView) -> RiskView:
        if (
            self.kind != "assumption"
            or self.resolution == "pending"
            or self.resolution_reason is None
        ):
            raise ValueError("Risk resolution requires a resolved assumption")
        if self.risk_id != risk.id or self.decision_id != risk.decision_id:
            raise ValueError("Risk and decision identities differ")
        return risk.model_copy(
            update={
                "status": "closed" if self.resolution == "confirmed" else "realized",
                "revision": risk.revision + 1,
                "resolution_reason": self.resolution_reason,
            }
        )


class RiskView(ImmutableDTO):
    # Preserve historical snapshot digests at the initial revision.
    revision: int = Field(default=1, ge=1, exclude_if=lambda value: value == 1)
    id: UUID
    decision_id: UUID
    consequences: str
    mitigation: str
    status: Literal["open", "closed", "realized"] = "open"
    resolution_reason: str | None = None


class CompletedCycle(DTO):
    cycle: int
    completed_at: datetime
    decision_ids: list[UUID]
    requirements: list[RequirementView] = Field(default_factory=list)


class ClarificationReviewCoverage(DTO):
    total_fragments: int = 0
    reviewed_fragments: int = 0
    total_history: int = 0
    reviewed_history: int = 0
    model_requests: int = 0
    complete: bool = False
    unreviewed_fragment_ids: list[str] = Field(default_factory=list)
    unreviewed_question_ids: list[UUID] = Field(default_factory=list)


class ClarificationMetadata(DTO):
    prompt_version: str
    review_prompt_version: str | None = None
    contract_version: str = "clarification-1"
    context_digest: str
    model_profile: ModelProfile
    coverage: ClarificationReviewCoverage | None = None
    review_start_requests: int | None = Field(default=None, ge=0)
    conflict_assessment_prompt_version: str | None = None


class ClarificationView(DTO):
    run_id: UUID
    history_id: UUID
    cycle: int = 0
    initialized: bool = False
    resume_pending: bool = False
    resume_version: int = 0
    metadata: ClarificationMetadata | None = None
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    decisions: list[DecisionResult] = Field(default_factory=list)
    risks: list[RiskView] = Field(default_factory=list)
    requirements: list[RequirementView] = Field(default_factory=list)
    completed_cycles: list[CompletedCycle] = Field(default_factory=list)
    conflict_assessments: list[ConflictAssessment] = Field(default_factory=list)


class CommandResult(DTO):
    operation_id: UUID
    run_id: UUID
    cycle: int
