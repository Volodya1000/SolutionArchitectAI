from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    DecisionResult,
    RemainderContent,
    RetainedRemainder,
)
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


class AssumptionContent(AnswerContent, RemainderContent):
    assumption: AssumptionDetails
    scope: Text


class VerificationContent(ImmutableDTO):
    resolution: Literal["confirm", "reject"]
    evidence: Text


type AssumptionPurpose = Literal["accept", "replace", "confirm", "refute"]


class PrepareAssumption(ReviewCommand):
    action: Literal["prepare_assumption"]
    last_message_id: UUID
    purpose: AssumptionPurpose


class RefineAssumption(ReviewVariant):
    action: Literal["refine_assumption"]
    content: AssumptionContent
    reason: Text


class RefineVerification(ReviewVariant):
    action: Literal["refine_verification"]
    content: VerificationContent


type AnswerAction = Annotated[
    PrepareAnswer
    | RefineAnswer
    | RejectAnswer
    | ApplyAnswer
    | PrepareAssumption
    | RefineAssumption
    | RefineVerification,
    Field(discriminator="action"),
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


class AssumptionProposal(ReviewEvent):
    kind: Literal["assumption"] = "assumption"
    proposal_id: UUID
    previous_id: UUID | None
    message_ids: tuple[UUID, ...]
    origin: Literal["model", "architect"]
    model: str | None
    purpose: Literal["accept", "replace"]
    content: AssumptionContent
    reason: Text
    decision_id: UUID | None = None
    expected_revision: int | None = None

    @model_validator(mode="after")
    def consistent_target(self) -> Self:
        if self.purpose == "replace" and not valid_replacement_target(
            self.decision_id, self.expected_revision
        ):
            raise ValueError("Replacement requires a decision and positive revision")
        if self.purpose == "accept" and (
            self.decision_id is not None or self.expected_revision is not None
        ):
            raise ValueError("Acceptance cannot target an existing decision")
        if self.purpose == "accept" and isinstance(self.content.remainder, RetainedRemainder):
            raise ValueError("Acceptance cannot retain an existing remainder")
        return self


class VerificationProposal(ReviewEvent):
    kind: Literal["verification"] = "verification"
    proposal_id: UUID
    previous_id: UUID | None
    message_ids: tuple[UUID, ...]
    origin: Literal["model", "architect"]
    model: str | None
    content: VerificationContent
    decision_id: UUID
    expected_revision: int


type ReviewProposal = AnswerProposal | AssumptionProposal | VerificationProposal


type AnswerEvent = Annotated[
    AnswerProposal
    | MoreInformation
    | RejectedAnswer
    | AppliedAnswer
    | AssumptionProposal
    | VerificationProposal,
    Field(discriminator="kind"),
]


class AnswerReview(ImmutableDTO):
    chat_id: UUID
    events: tuple[AnswerEvent, ...]
    current_basis: bool
    last_message_id: UUID | None


def valid_replacement_target(decision_id: UUID | None, revision: int | None) -> bool:
    return decision_id is not None and revision is not None and revision >= 1
