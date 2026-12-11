from typing import Final

from solution_architect_ai.application.errors.structured_errors import StructuredErrorCode
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetryReason,
)
from solution_architect_ai.application.models.outbound.extraction_retry_models import (
    ExtractionRetrySnapshot,
)
from solution_architect_ai.domain.runs import RunStatus

_TRANSIENT_ERRORS: Final[frozenset[str]] = frozenset(
    (StructuredErrorCode.UNAVAILABLE, StructuredErrorCode.TIMEOUT, StructuredErrorCode.CONNECTION)
)


def retry_block_reason(snapshot: ExtractionRetrySnapshot) -> ExtractionRetryReason | None:
    view: ExtractionView = snapshot.view
    if view.status != RunStatus.FAILED:
        return ExtractionRetryReason.STATUS_NOT_RETRYABLE
    if view.error_code not in _TRANSIENT_ERRORS:
        return ExtractionRetryReason.ERROR_NOT_RETRYABLE
    if snapshot.attempts_used >= 2:
        return ExtractionRetryReason.ATTEMPT_LIMIT
    if snapshot.execution_active:
        return ExtractionRetryReason.EXECUTION_ACTIVE
    if view.requests >= view.model_profile.retry.max_total_requests:
        return ExtractionRetryReason.REQUEST_BUDGET_EXHAUSTED
    if view.elapsed_seconds >= view.model_profile.retry.deadline_seconds:
        return ExtractionRetryReason.DEADLINE_EXHAUSTED
    if view.pipeline_versions != current_extraction_pipeline_versions():
        return ExtractionRetryReason.CONFIGURATION_CHANGED
    if snapshot.context_digest is None:
        return ExtractionRetryReason.CONTEXT_CHANGED
    return None
