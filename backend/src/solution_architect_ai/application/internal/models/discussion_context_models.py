from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
    RiskView,
)
from solution_architect_ai.application.models.inbound.data_models import ModelDataDiscussion
from solution_architect_ai.application.models.inbound.discussion_models import DiscussionView
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.requirement_refinement import RefinementAnchor


class DiscussionContextManifest(DTO):
    included_fragment_ids: list[str]
    omitted_fragment_count: int
    omission_reason: str


class DiscussionAnalysisContext(DTO):
    run_id: UUID
    history_id: UUID
    cycle: int
    initialized: bool
    resume_pending: bool
    resume_version: int
    requirements: list[RequirementView]
    questions: list[ClarificationQuestion]
    decisions: list[DecisionResult]
    risks: list[RiskView]


class DiscussionModelContext(DTO):
    approved_refinements: list[RefinementAnchor] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )
    subject: DiscussionView
    candidate_sources: list[SourceRef]
    source_fragments: list[SourceRef]
    context_manifest: DiscussionContextManifest
    analysis: DiscussionAnalysisContext | None
    model_data: ModelDataDiscussion | None = None
