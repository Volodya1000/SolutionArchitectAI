from uuid import UUID

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureView,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.clarification_step_models import (
    QuestionWindowResult,
)


class EvidenceFailureRecord(DTO):
    view: EvidenceFailureView
    step_key: str
    payload_json: str
    question_index: int
    evidence_index: int
    diagnostic: str


class EvidenceCorrectionAudit(DTO):
    failure_id: UUID
    actor_id: UUID
    actor_name: str
    reason: str
    previous_source: SourceRef
    corrected_source: SourceRef


class CorrectedQuestionStep(DTO):
    step_key: str
    result: QuestionWindowResult
    audit: EvidenceCorrectionAudit
