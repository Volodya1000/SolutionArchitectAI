from typing import Literal

from solution_architect_ai.application.internal.models.clarification_context_models import (
    ContextSource,
    DecisionHistoryContext,
    QuestionHistoryContext,
)
from solution_architect_ai.application.models.inbound.chat_dto import DTO


class SourceReviewSubject(DTO):
    text: str
    basis: str
    dependent_decision: str
    mandatory_conflict: str | None = None


class SourceReviewPayload(DTO):
    role: Literal["clarification_review"] = "clarification_review"
    question: SourceReviewSubject
    fragments: list[ContextSource]
    history: list[QuestionHistoryContext]
    decisions: list[DecisionHistoryContext]
