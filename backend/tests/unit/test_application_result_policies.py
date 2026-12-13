from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.analysis.analysis_readiness import (
    validate_analysis_selection,
)
from solution_architect_ai.application.internal.policies.extraction_results import (
    completed_extraction,
)
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    ClarificationView,
    CompletedCycle,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    CoverageView,
    ExtractionProgress,
    ExtractionView,
    RequirementView,
    StoredModelProfile,
    StoredRetryProfile,
)
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.domain.runs import RunStatus


def extraction() -> ExtractionView:
    return ExtractionView(
        id=UUID(int=1),
        status=RunStatus.RUNNING,
        progress=ExtractionProgress(total_parts=2),
        error_code=None,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        model="fake",
        model_profile=StoredModelProfile(
            base_url="http://fake/v1",
            model="fake",
            context_window=4096,
            output_limit=512,
            temperature=0,
            approximate_chars_per_token=2,
            concurrency=1,
            structured_mode=StructuredMode.JSON_TEXT,
            service_tokens=256,
            retry=StoredRetryProfile(
                network_retries=0,
                validation_retries=0,
                max_total_requests=2,
                deadline_seconds=10,
                request_timeout_seconds=5,
                backoff_initial=0,
                backoff_max=0,
                jitter=0,
            ),
        ),
        coverage=CoverageView(total_fragments=3),
        requirements=[],
        contract_version="extraction-1",
        prompt_version="1",
    )


@pytest.mark.parametrize("finalize", [False, True])
@pytest.mark.parametrize(
    "warnings", [[], ["cross_part_semantic_review_required"], ["stored_result_corrupt"]]
)
def test_completed_result_deduplicates_in_order_and_preserves_input(
    finalize: bool, warnings: list[str]
) -> None:
    original: ExtractionView = extraction()
    original.coverage.warnings = warnings
    before: str = original.model_dump_json()
    requirement: RequirementView = RequirementView(
        id=UUID(int=2),
        category=RequirementCategory.FUNCTIONAL,
        original_text="Retain reports",
        normalized_text="Retain reports",
        sources=[],
    )
    duplicate: RequirementView = requirement.model_copy(update={"id": UUID(int=3)})
    distinct: RequirementView = requirement.model_copy(
        update={"id": UUID(int=4), "normalized_text": "Retain approved reports"}
    )
    parts: list[PartResult] = [
        PartResult(part_id="first", requirements=[requirement], fragment_ids=["1"]),
        PartResult(part_id="second", requirements=[duplicate, distinct], fragment_ids=["2", "3"]),
    ]

    result: ExtractionView = completed_extraction(original, parts, 2.5, finalize=finalize)

    assert original.model_dump_json() == before
    assert result.requirements == [requirement, distinct]
    assert result.candidates_saved
    assert result.status == (RunStatus.COMPLETED if finalize else RunStatus.RUNNING)
    assert result.coverage.processed_fragments == 3
    assert result.coverage.complete == (warnings != ["stored_result_corrupt"])
    assert result.elapsed_seconds == 2.5


@pytest.mark.parametrize(
    "changed", ["none", "coverage", "pending", "cycle", "completion", "requirements"]
)
def test_analysis_selection_requires_the_unchanged_completed_cycle(changed: str) -> None:
    selected: ExtractionView = extraction()
    selected.status = RunStatus.COMPLETED
    selected.progress.completed_parts = selected.progress.total_parts
    if changed != "coverage":
        selected.coverage.processed_fragments = selected.coverage.total_fragments
        selected.coverage.complete = True
    view: ClarificationView = ClarificationView(
        run_id=selected.id,
        history_id=UUID(int=10),
        initialized=True,
        cycle=2 if changed == "cycle" else 1,
        resume_pending=changed == "pending",
        completed_cycles=[]
        if changed == "completion"
        else [
            CompletedCycle(
                cycle=1,
                completed_at=selected.created_at,
                decision_ids=[],
            )
        ],
    )
    if changed == "requirements":
        view.requirements = [
            RequirementView(
                id=UUID(int=2),
                category=RequirementCategory.FUNCTIONAL,
                original_text="Changed",
                normalized_text="Changed",
                sources=[],
            )
        ]
    assert_analysis_selection(selected, view, accepted=changed == "none")


@pytest.mark.parametrize(
    "changed",
    [
        "none",
        "substitution",
        "duplicate_record",
        "duplicate_id",
        "late_answer",
        "late_resolution",
        "duplicate_cycle",
    ],
)
def test_analysis_selection_freezes_decisions_at_completion(changed: str) -> None:
    selected: ExtractionView = extraction()
    selected.status = RunStatus.COMPLETED
    selected.progress.completed_parts = selected.progress.total_parts
    selected.coverage.processed_fragments = selected.coverage.total_fragments
    selected.coverage.complete = True
    completed_at: datetime = selected.created_at + timedelta(hours=1)
    later: datetime = completed_at + timedelta(microseconds=1)
    decision: DecisionResult = DecisionResult(
        operation_id=UUID(int=3),
        run_id=selected.id,
        question_id=UUID(int=4),
        question_revision=1,
        decision_id=UUID(int=5),
        kind="answer",
        text="Keep reports",
        basis="Retention policy",
        author_id=UUID(int=6),
        author="Owner",
        created_at=later if changed == "late_answer" else completed_at,
        requirement_ids=(),
    )
    resolution: DecisionResult = DecisionResult(
        operation_id=UUID(int=7),
        run_id=selected.id,
        question_id=UUID(int=8),
        question_revision=1,
        decision_id=UUID(int=9),
        kind="assumption",
        text="Retention period is one year",
        basis=decision.basis,
        author_id=decision.author_id,
        author=decision.author,
        created_at=selected.created_at,
        requirement_ids=(),
        assumption=AssumptionDetails(
            responsible="Owner",
            verification_condition="Review",
            consequences="Risk",
            mitigation="Audit",
        ),
        risk_id=UUID(int=13),
        resolved_by=decision.author_id,
        resolved_author=decision.author,
        resolution_reason="Reviewed",
        resolution="confirmed",
        resolved_at=later if changed == "late_resolution" else completed_at,
    )
    completed: CompletedCycle = CompletedCycle(
        cycle=1,
        completed_at=completed_at,
        decision_ids=[
            UUID(int=12) if changed == "substitution" else decision.decision_id,
            resolution.decision_id,
        ],
    )
    view: ClarificationView = ClarificationView(
        run_id=selected.id,
        history_id=UUID(int=10),
        initialized=True,
        cycle=1,
        decisions=[decision, resolution],
        completed_cycles=[completed],
    )
    if changed == "duplicate_cycle":
        view.completed_cycles.append(completed)
    if changed == "duplicate_record":
        view.decisions.append(decision)
    if changed == "duplicate_id":
        view.completed_cycles[0].decision_ids.append(decision.decision_id)
    assert_analysis_selection(selected, view, accepted=changed == "none")


def assert_analysis_selection(
    selected: ExtractionView, view: ClarificationView, *, accepted: bool
) -> None:
    command: ImportAnalysis = ImportAnalysis(
        operation_id=UUID(int=11),
        expected_version=0,
        run_id=selected.id,
        expected_cycle=1,
        expected_resume_version=0,
    )

    if accepted:
        validate_analysis_selection(selected, view, command)
    else:
        with pytest.raises(ArchitectureFailure) as failure:
            validate_analysis_selection(selected, view, command)
        assert failure.value.code == "analysis_version_conflict"


class TransportValue(DTO):
    value: str = "default"


def test_neutral_dto_preserves_pydantic_transport_configuration() -> None:
    with pytest.raises(ValidationError, match="extra_forbidden"):
        TransportValue.model_validate({"value": "explicit", "unknown": 1})
    assert TransportValue.model_json_schema(mode="serialization")["required"] == ["value"]
    assert TransportValue.model_validate(SimpleNamespace(value="stored")).value == "stored"
    assert TransportValue().model_dump_json() == '{"value":"default"}'
