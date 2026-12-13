from typing import Literal

from pydantic import Field

from solution_architect_ai.application.internal.models.clarification_context_models import (
    ContextSource,
    DecisionHistoryContext,
    QuestionHistoryContext,
)
from solution_architect_ai.application.models.dto import DTO


class SourceReviewSubject(DTO):
    text: str = ""
    basis: str = ""
    dependent_decision: str = ""
    mandatory_conflict: str | None = None
    subject_fragment_ids: list[str] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )


class SourceReviewComponent(SourceReviewSubject):
    component_index: int


class SourceReviewPayload(DTO):
    role: Literal["clarification_review"] = "clarification_review"
    question: SourceReviewSubject
    fragments: list[ContextSource]
    history: list[QuestionHistoryContext]
    decisions: list[DecisionHistoryContext]
    components: list[SourceReviewComponent] = Field(
        default_factory=list, exclude_if=lambda value: not value
    )
