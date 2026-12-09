from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView


class AddendumBasis(DTO):
    decision: DecisionResult
    question: ClarificationQuestion


class AddendumDecisionPin(DTO):
    decision_id: UUID
    revision: Annotated[int, Field(ge=1)]


class PrepareBrdAddendum(DTO):
    decisions: Annotated[list[AddendumDecisionPin], Field(min_length=1, max_length=100)]

    @model_validator(mode="after")
    def unique_decisions(self) -> PrepareBrdAddendum:
        if len({pin.decision_id for pin in self.decisions}) != len(self.decisions):
            raise ValueError("Duplicate decisions")
        return self


class SaveBrdAddendum(PrepareBrdAddendum):
    operation_id: UUID
    text: Annotated[str, StringConstraints(min_length=1, max_length=50000)]

    @model_validator(mode="after")
    def nonblank_text(self) -> SaveBrdAddendum:
        if not self.text.strip():
            raise ValueError("Addendum text is blank")
        return self


class PreparedBrdAddendum(DTO):
    source: DocumentVersionView
    basis: list[AddendumBasis]
    text: str


class BrdAddendumView(DTO):
    id: UUID
    operation_id: UUID
    source_version_id: UUID
    source_sha256: str
    task_id: UUID
    author_id: UUID
    author: str
    created_at: datetime
    text: str
    sha256: str
    size: int
    storage_key: str
    basis: list[AddendumBasis]
