from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.clarification_models import DecisionResult
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO


class AnswerContent(ImmutableDTO):
    text: Text
    basis: Text


class ReviewCommand(DTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=0)]


class PrepareAnswer(ReviewCommand):
    action: Literal["prepare"]
    last_message_id: UUID


class ReviewVariant(ReviewCommand):
    proposal_id: UUID


class RefineAnswer(ReviewVariant):
    action: Literal["refine"]
    answer: AnswerContent


class RejectAnswer(ReviewVariant):
    action: Literal["reject"]
    reason: Text


class ApplyAnswer(ReviewVariant):
    action: Literal["apply"]


type AnswerAction = Annotated[
    PrepareAnswer | RefineAnswer | RejectAnswer | ApplyAnswer, Field(discriminator="action")
]


class ReviewEvent(ImmutableDTO):
    operation_id: UUID
    version: int
    author_id: UUID
    author: str
    created_at: datetime


class AnswerProposal(ReviewEvent):
    kind: Literal["answer"] = "answer"
    proposal_id: UUID
    previous_id: UUID | None
    message_ids: tuple[UUID, ...]
    origin: Literal["model", "architect"]
    model: str | None
    answer: AnswerContent


class MoreInformation(ReviewEvent):
    kind: Literal["clarify"] = "clarify"
    question: Text
    message_ids: tuple[UUID, ...]


class RejectedAnswer(ReviewEvent):
    kind: Literal["rejected"] = "rejected"
    proposal_id: UUID
    reason: Text


class AppliedAnswer(ReviewEvent):
    kind: Literal["applied"] = "applied"
    proposal_id: UUID
    receipt: DecisionResult


type AnswerEvent = Annotated[
    AnswerProposal | MoreInformation | RejectedAnswer | AppliedAnswer, Field(discriminator="kind")
]


class AnswerReview(ImmutableDTO):
    chat_id: UUID
    events: tuple[AnswerEvent, ...]
    current_basis: bool
    last_message_id: UUID | None
