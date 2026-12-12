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
    evidence_retry: bool = (
        view.error_code == StructuredErrorCode.EVIDENCE_INVALID
        and view.candidates_saved
        and view.progress.completed_parts == view.progress.total_parts > 0
    )
    checks: tuple[tuple[bool, ExtractionRetryReason], ...] = (
        (view.status != RunStatus.FAILED, ExtractionRetryReason.STATUS_NOT_RETRYABLE),
        (
            view.error_code not in _TRANSIENT_ERRORS and not evidence_retry,
            ExtractionRetryReason.ERROR_NOT_RETRYABLE,
        ),
        (snapshot.attempts_used >= 2, ExtractionRetryReason.ATTEMPT_LIMIT),
        (snapshot.execution_active, ExtractionRetryReason.EXECUTION_ACTIVE),
        (
            view.requests >= view.model_profile.retry.max_total_requests,
            ExtractionRetryReason.REQUEST_BUDGET_EXHAUSTED,
        ),
        (
            view.elapsed_seconds >= view.model_profile.retry.deadline_seconds,
            ExtractionRetryReason.DEADLINE_EXHAUSTED,
        ),
        (
            view.pipeline_versions != current_extraction_pipeline_versions(),
            ExtractionRetryReason.CONFIGURATION_CHANGED,
        ),
        (snapshot.context_digest is None, ExtractionRetryReason.CONTEXT_CHANGED),
    )
    return next((reason for blocked, reason in checks if blocked), None)
