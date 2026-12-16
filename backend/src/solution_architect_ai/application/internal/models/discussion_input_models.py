from datetime import datetime
from typing import Literal

from pydantic import Field

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    QuestionStatus,
)
from solution_architect_ai.application.models.inbound.data_models import ModelDataDiscussion
from solution_architect_ai.application.models.inbound.requirement_refinement import RefinementAnchor
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


class DiscussionInputEvidence(DTO):
    fragment_id: str
    quote: str
    status: EvidenceStatus
    reason: str | None


class DiscussionInputSource(DiscussionInputEvidence):
    location: str


class DiscussionInputRequirement(DTO):
    id: str
    category: RequirementCategory
    original_text: str
    normalized_text: str
    sources: list[DiscussionInputEvidence]


class DiscussionInputQuestion(DTO):
    id: str
    revision: int
    text: str
    basis: str
    dependent_decision: str
    blocking: bool
    status: QuestionStatus
    mandatory_conflict: str | None
    requirement_ids: list[str]
    sources: list[DiscussionInputEvidence]


class DiscussionInputDecision(DTO):
    id: str
    revision: int
    question_id: str
    question_revision: int
    applies_to_current_question: bool
    analysis: str
    requirement_ids: list[str]
    kind: Literal["answer", "assumption"]
    text: str
    basis: str
    author: str
    created_at: datetime
    assumption: AssumptionDetails | None
    resolution: Literal["pending", "confirmed", "rejected"]
    resolution_reason: str | None
    scope: str | None = Field(default=None, exclude_if=lambda value: value is None)
    open_remainder_question: str | None = Field(
        default=None, exclude_if=lambda value: value is None
    )


class DiscussionInputRisk(DTO):
    id: str
    decision_id: str
    consequences: str
    mitigation: str
    status: Literal["open", "closed", "realized"]
    resolution_reason: str | None


class DiscussionInputAnalysis(DTO):
    id: str
    requirements: list[DiscussionInputRequirement]
    questions: list[DiscussionInputQuestion]
    decisions: list[DiscussionInputDecision]
    risks: list[DiscussionInputRisk]


class DiscussionInputSubject(DTO):
    kind: Literal["question", "assumption", "requirement", "source", "decision", "model_data"]
    title: str
    requirement_id: str | None
    fragment_id: str | None


class DiscussionInput(DTO):
    approved_refinements: list[RefinementAnchor] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )
    model_data: ModelDataDiscussion | None = None
    subject: DiscussionInputSubject
    candidate_sources: list[DiscussionInputEvidence]
    source_fragments: list[DiscussionInputSource]
    analysis: DiscussionInputAnalysis | None
    omitted_fragment_count: int
    omission_reason: str
