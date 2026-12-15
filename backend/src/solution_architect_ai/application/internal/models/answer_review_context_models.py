from typing import Literal
from uuid import UUID

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerEvent,
    AssumptionPurpose,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
    RiskView,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.domain.messages import MessageRole


class ReviewMessage(DTO):
    id: UUID
    role: MessageRole
    content: str


class ReviewInput(DTO):
    target_question: ClarificationQuestion
    considered_assumption: DecisionResult | None
    related_questions: list[ClarificationQuestion]
    related_decisions: list[DecisionResult]
    risks: list[RiskView]
    requirements: list[RequirementView]
    source_fragments: list[SourceRef]
    conversation: list[ReviewMessage]
    latest_review: AnswerEvent | None
    purpose: AssumptionPurpose | Literal["answer"]
