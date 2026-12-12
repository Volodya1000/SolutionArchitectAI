from datetime import UTC, datetime
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.extraction_errors import StoredExtractionCorrupt
from solution_architect_ai.application.models.inbound.extraction_models import (
    CoverageView,
    ExtractionProgress,
    ExtractionStart,
    ExtractionView,
    StoredModelProfile,
    StoredRetryProfile,
)
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.config.models import RetryConfig
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.extractions.extraction_models import ExtractionRow
from solution_architect_ai.persistence.extractions.extraction_store import extraction_view


def stored_extraction() -> ExtractionRow:
    command: ExtractionStart = ExtractionStart(
        operation_id=UUID(int=1), version_ids=[UUID(int=2)], analysis_scope="Scope"
    )
    view: ExtractionView = ExtractionView(
        id=UUID(int=3),
        status=RunStatus.COMPLETED,
        progress=ExtractionProgress(),
        error_code="continuation_failed",
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        model="fake",
        version_ids=command.version_ids,
        analysis_scope=command.analysis_scope,
        model_profile=StoredModelProfile(
            base_url="http://fake/v1",
            model="fake",
            context_window=4096,
            output_limit=512,
            temperature=0.2,
            approximate_chars_per_token=1,
            concurrency=1,
            structured_mode=StructuredMode.JSON_TEXT,
            service_tokens=256,
            retry=StoredRetryProfile.model_validate(RetryConfig().model_dump()),
        ),
        contract_version="extraction-1",
        prompt_version="1",
        coverage=CoverageView(),
        requirements=[],
    )
    return ExtractionRow(
        id=view.id,
        task_id=UUID(int=4),
        operation_id=command.operation_id,
        payload_digest="a" * 64,
        config_digest="b" * 64,
        command_json=command.model_dump_json(),
        snapshot_json=view.model_dump_json(),
        status=view.status,
        requests=0,
        network_failures=0,
        corrections=0,
        created_at=view.created_at,
    )


@pytest.mark.parametrize("field", ["id", "status", "operation_id"])
def test_extraction_hydration_rejects_contradictory_projections(field: str) -> None:
    row: ExtractionRow = stored_extraction()
    setattr(row, field, RunStatus.CANCELLED if field == "status" else UUID(int=99))
    with pytest.raises(StoredExtractionCorrupt):
        extraction_view(row)


def test_completed_extraction_can_report_a_later_continuation_failure() -> None:
    view: ExtractionView = extraction_view(stored_extraction())
    assert view.status == RunStatus.COMPLETED
    assert view.error_code == "continuation_failed"
