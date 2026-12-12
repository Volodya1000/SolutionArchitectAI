from dataclasses import replace
from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

import pytest

from solution_architect_ai.application.internal.policies.extraction_retry_policy import (
    retry_block_reason,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    CoverageView,
    ExtractionProgress,
    ExtractionView,
    StoredModelProfile,
)
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetryReason,
)
from solution_architect_ai.application.models.outbound.extraction_retry_models import (
    ExtractionRetrySnapshot,
)
from solution_architect_ai.config.models import LLMSettings, RetryConfig
from solution_architect_ai.domain.runs import RunStatus

pytestmark: Final[list[pytest.MarkDecorator]] = []


@pytest.mark.parametrize(
    "changed_field", [None, "extraction_prompt_version", "structured_prompt_version"]
)
def test_only_exact_supported_p03_pipeline_can_resume(changed_field: str | None) -> None:
    versions: ExtractionPipelineVersions = ExtractionPipelineVersions(
        extraction_prompt_version="extract-5",
        extraction_contract_version="requirements-1",
        clarification_prompt_version="clarify-5",
        clarification_contract_version="clarification-1",
        clarification_review_prompt_version="clarify-review-2",
        conflict_assessment_prompt_version="conflict-assessment-1",
        structured_prompt_version="structured-4",
        extraction_context_contract_version="adaptive-context-1",
    )
    if changed_field is not None:
        versions = ExtractionPipelineVersions.model_validate(
            {**versions.model_dump(), changed_field: "unsupported"}
        )
    result: ExtractionRetryReason | None = retry_block_reason(
        retry_snapshot(pipeline_versions=versions)
    )
    assert result == (ExtractionRetryReason.CONFIGURATION_CHANGED if changed_field else None)


def retry_snapshot(**changes: object) -> ExtractionRetrySnapshot:
    settings: LLMSettings = LLMSettings(
        retry=RetryConfig(max_total_requests=4, deadline_seconds=30, request_timeout_seconds=10)
    )
    profile: StoredModelProfile = StoredModelProfile.model_validate(
        settings.model_dump(mode="json", exclude={"api_key"})
    )
    view: ExtractionView = ExtractionView.model_validate(
        {
            "id": uuid4(),
            "status": RunStatus.FAILED,
            "progress": ExtractionProgress(completed_parts=1, total_parts=2),
            "error_code": "unavailable",
            "created_at": datetime.now(UTC),
            "model": "fake-chat",
            "model_profile": profile,
            "coverage": CoverageView(),
            "requirements": [],
            "requests": 3,
            "network_failures": 1,
            "corrections": 1,
            "elapsed_seconds": 29,
            "contract_version": "requirements-1",
            "prompt_version": "extract-4",
            "pipeline_versions": current_extraction_pipeline_versions(),
            **changes,
        }
    )
    return ExtractionRetrySnapshot(view, 0, context_digest="unchanged-plan")


@pytest.mark.parametrize(
    "status",
    [
        RunStatus.QUEUED,
        RunStatus.RUNNING,
        RunStatus.WAITING_INPUT,
        RunStatus.CANCELLING,
        RunStatus.COMPLETED,
        RunStatus.CANCELLED,
    ],
)
def test_retry_does_not_reopen_nonfailed_runs(status: RunStatus) -> None:
    assert (
        retry_block_reason(retry_snapshot(status=status))
        == ExtractionRetryReason.STATUS_NOT_RETRYABLE
    )


@pytest.mark.parametrize(
    "error",
    [
        "unsupported",
        "rejected",
        "schema_invalid",
        "context_changed",
        "document_file_corrupt",
        "budget_exhausted",
        "deadline_exceeded",
        None,
    ],
)
def test_retry_only_accepts_transient_provider_errors(error: str | None) -> None:
    assert (
        retry_block_reason(retry_snapshot(error_code=error))
        == ExtractionRetryReason.ERROR_NOT_RETRYABLE
    )


@pytest.mark.parametrize("error", ["unavailable", "timeout", "connection"])
def test_consumed_automatic_retry_does_not_reset_or_forbid_explicit_retry(error: str) -> None:
    snapshot: ExtractionRetrySnapshot = retry_snapshot(error_code=error)
    assert retry_block_reason(snapshot) is None
    assert snapshot.view.network_failures == snapshot.view.model_profile.retry.network_retries == 1


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"requests": 4}, ExtractionRetryReason.REQUEST_BUDGET_EXHAUSTED),
        ({"requests": 5}, ExtractionRetryReason.REQUEST_BUDGET_EXHAUSTED),
        ({"elapsed_seconds": 30}, ExtractionRetryReason.DEADLINE_EXHAUSTED),
        ({"elapsed_seconds": 31}, ExtractionRetryReason.DEADLINE_EXHAUSTED),
        ({"pipeline_versions": None}, ExtractionRetryReason.CONFIGURATION_CHANGED),
    ],
)
def test_retry_preserves_budget_and_pipeline_boundaries(
    changes: dict[str, object], reason: ExtractionRetryReason
) -> None:
    assert retry_block_reason(retry_snapshot(**changes)) == reason


def test_retry_rejects_third_command_live_execution_and_missing_plan() -> None:
    snapshot: ExtractionRetrySnapshot = retry_snapshot()
    assert (
        retry_block_reason(replace(snapshot, attempts_used=2))
        == ExtractionRetryReason.ATTEMPT_LIMIT
    )
    assert (
        retry_block_reason(replace(snapshot, execution_active=True))
        == ExtractionRetryReason.EXECUTION_ACTIVE
    )
    assert (
        retry_block_reason(replace(snapshot, context_digest=None))
        == ExtractionRetryReason.CONTEXT_CHANGED
    )


def test_evidence_failure_can_retry_saved_candidates_without_reopening_extraction() -> None:
    snapshot: ExtractionRetrySnapshot = retry_snapshot(
        error_code="evidence_invalid",
        candidates_saved=True,
        progress=ExtractionProgress(completed_parts=2, total_parts=2),
    )
    assert retry_block_reason(snapshot) is None


def test_evidence_failure_before_saving_candidates_requires_a_new_analysis() -> None:
    assert (
        retry_block_reason(retry_snapshot(error_code="evidence_invalid"))
        == ExtractionRetryReason.ERROR_NOT_RETRYABLE
    )
