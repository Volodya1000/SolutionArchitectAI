from typing import Annotated, Literal

from pydantic import Field

from solution_architect_ai.application.internal.models.source_selection import SourceIdentifiers
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.outbound.evidence_models import Evidence


class QuestionCandidate(DTO):
    gap_key: Text
    text: Text
    basis: Text
    dependent_decision: Text
    blocking: bool
    requirement_ids: Annotated[list[str], Field(min_length=1)]
    evidence: Annotated[list[Evidence], Field(min_length=1)]
    changed_basis: bool = False


class ClarificationSet(DTO):
    questions: Annotated[list[QuestionCandidate], Field(max_length=100)]


class QuestionSelection(DTO):
    gap_key: Text
    text: Text
    basis: Text
    dependent_decision: Text
    blocking: bool
    subject_fragment_ids: SourceIdentifiers
    changed_basis: bool = False


class ClarificationSelection(DTO):
    questions: Annotated[list[QuestionSelection], Field(max_length=100)]


class RowOutcome(DTO):
    requirement_id: Text
    operation: Text
    completion: Text
    status: Literal["settled", "lookup", "receipt_pending", "registration_pending", "other"]
    reason: Text
    gap_key: Text | None


class RowSelection(DTO):
    outcomes: list[RowOutcome]
    questions: Annotated[list[QuestionSelection], Field(max_length=100)]


class TableSelection(DTO):
    conflicts: Annotated[list[QuestionSelection], Field(max_length=100)]
    outcomes: list[RowOutcome]
    questions: Annotated[list[QuestionSelection], Field(max_length=100)]


class OperationResult(DTO):
    requirement_id: Text
    operation: Text
    result_kind: Literal[
        "recipient_gets_records",
        "external_registration",
        "actor_confirmation",
        "notification",
        "lookup",
        "local_change",
        "other",
    ]
    completion: Text
    pending_rule_ids: Annotated[list[Text], Field(max_length=20)]
    reason: Text
    pending_question: QuestionSelection | None


class OperationSelection(DTO):
    conflicts: Annotated[list[QuestionSelection], Field(max_length=100)]
    outcomes: list[OperationResult]
    questions: Annotated[list[QuestionSelection], Field(max_length=100)]


class ExternalResult(DTO):
    event_fragment_id: Text
    result_fragment_id: Text
    language: Literal["ru", "en"]
    gap_key: Text
    pending_rule_ids: Annotated[list[Text], Field(max_length=20)]
    changed_basis: bool = False


class BoundOperation(DTO):
    requirement_id: Text
    result_kind: Literal[
        "external_result", "actor_confirmation", "notification", "lookup", "local_change", "other"
    ]
    external: ExternalResult | None
    reason: Text


class BoundOperationSelection(DTO):
    conflicts: Annotated[list[QuestionSelection], Field(max_length=100)]
    outcomes: list[BoundOperation]
    questions: Annotated[list[QuestionSelection], Field(max_length=100)]


type SelectedQuestions = (
    ClarificationSelection
    | RowSelection
    | TableSelection
    | OperationSelection
    | BoundOperationSelection
)
