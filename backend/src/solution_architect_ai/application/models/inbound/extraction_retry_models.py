from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.evidence_recovery_models import (
    EvidenceFailureView,
    SourceCorrection,
)


class ExtractionRetryReason(StrEnum):
    STATUS_NOT_RETRYABLE = "status_not_retryable"
    ERROR_NOT_RETRYABLE = "error_not_retryable"
    ATTEMPT_LIMIT = "attempt_limit"
    REQUEST_BUDGET_EXHAUSTED = "request_budget_exhausted"
    DEADLINE_EXHAUSTED = "deadline_exhausted"
    CONFIGURATION_CHANGED = "configuration_changed"
    SOURCE_CHANGED = "source_changed"
    CONTEXT_CHANGED = "context_changed"
    EXECUTION_ACTIVE = "execution_active"
    PERMISSION_DENIED = "permission_denied"
    SOURCE_CORRECTION_INVALID = "source_correction_invalid"


class ExtractionRetry(DTO):
    operation_id: UUID
    expected_requests: Annotated[int, Field(ge=0)]
    source_correction: SourceCorrection | None = None


class ExtractionRetryReceipt(DTO):
    operation_id: UUID
    run_id: UUID
    retry_number: Annotated[int, Field(ge=1, le=2)]
    expected_requests: Annotated[int, Field(ge=0)]
    status: Literal["queued"] = "queued"


class ExtractionRetryAvailability(DTO):
    eligible: bool
    attempts_used: Annotated[int, Field(ge=0, le=2)]
    max_attempts: Literal[2] = 2
    expected_requests: Annotated[int, Field(ge=0)]
    reason: ExtractionRetryReason | None
    phase: Literal["extraction", "clarifications"] = "extraction"
    saved_requirements: int = 0
    verified_requirements: int = 0
    failure: EvidenceFailureView | None = None
