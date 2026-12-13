"""Select the recorded P04 cycles without rewriting the parser's coverage report."""

import gzip
from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest
from pydantic import TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.analysis.analysis_readiness import (
    validate_analysis_selection,
)
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.domain.runs import RunStatus

ARCHIVE: Final[Path] = (
    Path(__file__).parents[3] / "docs/technical/evidence/pilot-P04/large-context/analyses.json.gz"
)
LAYOUT: Final[str] = "pdf_layout_and_tables_require_manual_review"


def saved_cycle(label: str) -> tuple[ExtractionView, ClarificationView, ImportAnalysis]:
    records: dict[str, dict[str, object]] = TypeAdapter(dict[str, dict[str, object]]).validate_json(
        gzip.decompress(ARCHIVE.read_bytes())
    )
    record: dict[str, object] = records[f"final/{label}"]
    run: ExtractionView = ExtractionView.model_validate(record["run"])
    view: ClarificationView = ClarificationView.model_validate(record["clarifications"])
    command: ImportAnalysis = ImportAnalysis(
        operation_id=uuid4(),
        expected_version=0,
        run_id=run.id,
        expected_cycle=view.cycle,
        expected_resume_version=view.resume_version,
    )
    return run, view, command


@pytest.mark.parametrize("label", ["primary-A", "repeat-A", "primary-B", "repeat-B"])
def test_select_saved_analysis_without_changing_coverage(label: str) -> None:
    run: ExtractionView
    view: ClarificationView
    command: ImportAnalysis
    run, view, command = saved_cycle(label)
    before: str = run.model_dump_json()

    validate_analysis_selection(run, view, command)

    assert run.model_dump_json() == before
    if label.endswith("-A"):
        assert run.coverage.processed_fragments == run.coverage.total_fragments == 189
        assert not run.coverage.complete
        assert run.coverage.warnings == [LAYOUT]


@pytest.mark.parametrize(
    ("processed", "total", "complete", "warnings"),
    [
        (188, 189, False, [LAYOUT]),
        (188, 189, True, []),
        (190, 189, False, [LAYOUT]),
        (0, 0, False, [LAYOUT]),
        (189, 189, False, []),
        (189, 189, False, [LAYOUT, "pdf_pages_without_text:2,4"]),
        (189, 189, True, [LAYOUT, "pdf_pages_without_text:2"]),
        (189, 189, False, [LAYOUT, "stored_result_corrupt"]),
        (189, 189, False, [LAYOUT, "unknown_warning"]),
    ],
)
def test_layout_warning_cannot_hide_incomplete_processing(
    processed: int, total: int, complete: bool, warnings: list[str]
) -> None:
    run: ExtractionView
    view: ClarificationView
    command: ImportAnalysis
    run, view, command = saved_cycle("primary-A")
    run.coverage.processed_fragments = processed
    run.coverage.total_fragments = total
    run.coverage.complete = complete
    run.coverage.warnings = warnings

    with pytest.raises(ArchitectureFailure, match="complete, unchanged"):
        validate_analysis_selection(run, view, command)


def test_pdf_cannot_bypass_an_open_mandatory_question() -> None:
    run: ExtractionView
    view: ClarificationView
    command: ImportAnalysis
    run, view, command = saved_cycle("primary-A")
    view.questions = saved_cycle("primary-C")[1].questions
    assert any(question.blocks_completion for question in view.questions)

    with pytest.raises(ArchitectureFailure, match="complete, unchanged"):
        validate_analysis_selection(run, view, command)


@pytest.mark.parametrize("changed", ["parts", "review", "cycle", "status", "resume"])
def test_pdf_still_requires_completed_review_and_cycle(changed: str) -> None:
    run: ExtractionView
    view: ClarificationView
    command: ImportAnalysis
    run, view, command = saved_cycle("primary-A")
    if changed == "parts":
        run.progress.completed_parts = 0
    elif changed == "review":
        assert view.metadata is not None
        assert view.metadata.coverage is not None
        view.metadata.coverage.complete = False
    elif changed == "cycle":
        view.completed_cycles = []
    elif changed == "status":
        run.status = RunStatus.RUNNING
    else:
        view.resume_pending = True

    with pytest.raises(ArchitectureFailure, match="complete, unchanged"):
        validate_analysis_selection(run, view, command)
