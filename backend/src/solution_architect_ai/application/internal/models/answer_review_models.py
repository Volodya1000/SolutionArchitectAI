from typing import Final, Literal, Self
from uuid import UUID, uuid4

from pydantic import Field, model_validator

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerContent,
    AssumptionContent,
    ReviewEvent,
    VerificationContent,
)
from solution_architect_ai.application.models.inbound.chat_dto import Text

type ReviewIntent = Literal[
    "substantive",
    "agreement",
    "partial_agreement",
    "ambiguous_agreement",
    "objection",
    "hypothesis",
    "clarification",
]


UNSUPPORTED_REVIEW_INTENTS: Final[frozenset[ReviewIntent]] = frozenset(
    {"ambiguous_agreement", "hypothesis", "clarification"}
)


class MessageEvidence(DTO):
    message_id: UUID
    quote: Text


class CandidateEvidence(DTO):
    intent: ReviewIntent
    references: list[MessageEvidence]


class AnswerCandidate(CandidateEvidence):
    kind: Literal["answer", "clarify"]
    answer: AnswerContent | None
    question: Text | None
    support: Text | None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.kind == "answer") != (self.answer is not None) or (self.kind == "clarify") != (
            self.question is not None
        ):
            raise ValueError("Expected either an answer or a follow-up question")
        if (self.kind == "answer") != (self.support is not None):
            raise ValueError("An answer requires a quote")
        return self


class AssumptionCandidate(CandidateEvidence):
    kind: Literal["assumption", "verification", "clarify"]
    assumption: AssumptionContent | None
    verification: VerificationContent | None
    question: Text | None
    reason: Text | None
    support: Text | None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (
            sum(item is not None for item in (self.assumption, self.verification, self.question))
            != 1
        ):
            raise ValueError("Expected one review outcome")
        if (
            (self.kind == "assumption") != (self.assumption is not None)
            or (self.kind == "verification") != (self.verification is not None)
            or (self.kind == "clarify") != (self.question is not None)
        ):
            raise ValueError("Inconsistent review outcome")
        if self.kind != "clarify" and (self.support is None or self.reason is None):
            raise ValueError("Proposal requires support and reason")
        return self


class AssumptionDraft(DTO):
    output_language: Text
    candidate: AssumptionCandidate


class ProposalMetadata(ReviewEvent):
    proposal_id: UUID = Field(default_factory=uuid4)
    previous_id: UUID | None
    message_ids: tuple[UUID, ...]
    origin: Literal["model", "architect"]
    model: str | None
