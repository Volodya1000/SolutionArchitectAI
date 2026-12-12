from datetime import UTC, datetime
from uuid import UUID

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.models.inbound.clarification_models import DecisionResult
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisQuestion,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validation import validate_model


def answer_payload() -> dict[str, object]:
    return {
        "operation_id": UUID(int=1),
        "run_id": UUID(int=2),
        "question_id": UUID(int=3),
        "question_revision": 1,
        "decision_id": UUID(int=4),
        "kind": "answer",
        "text": "Answer",
        "basis": "Basis",
        "author_id": UUID(int=5),
        "author": "Architect",
        "created_at": datetime(2026, 12, 1, tzinfo=UTC),
        "requirement_ids": [],
    }


@pytest.mark.parametrize(
    "changes",
    [
        {"kind": "assumption"},
        {"resolution": "confirmed"},
        {"resolved_by": UUID(int=9)},
        {"question_revision": 0},
        {"revision": 0},
    ],
)
def test_decision_result_rejects_invalid_content_and_resolution(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        DecisionResult.model_validate(answer_payload() | changes)


def test_decision_copy_revalidates_content() -> None:
    decision: DecisionResult = DecisionResult.model_validate(answer_payload())
    with pytest.raises(ValueError, match="content and risk"):
        decision.model_copy(update={"kind": "assumption"})


def test_imported_analysis_retains_broken_answer_with_diagnostics() -> None:
    question: AnalysisQuestion = AnalysisQuestion(
        UUID(int=3), "gap", 1, "Question", "Basis", "Decision", False, (), ()
    )
    answer: AnalysisAnswer = AnalysisAnswer(
        UUID(int=1),
        UUID(int=2),
        question.id,
        1,
        UUID(int=4),
        "assumption",
        "Text",
        "Basis",
        UUID(int=5),
        "Architect",
        datetime(2026, 12, 1, tzinfo=UTC),
        (),
        resolution="confirmed",
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=99),
        "Candidate",
        analysis=AnalysisSnapshot(
            answer.run_id, 0, 0, "a" * 64, (), questions=(question,), answers=(answer,)
        ),
    )

    assert any(
        issue.entity_id == answer.decision_id and issue.field == "analysis.answers"
        for issue in validate_model(model).issues
    )


@pytest.mark.parametrize(("revision", "status"), [(0, "open"), (1, "impossible")])
def test_imported_question_does_not_lose_revision_or_status_constraints(
    revision: int, status: str
) -> None:
    question: AnalysisQuestion = AnalysisQuestion(
        UUID(int=1), "gap", revision, "Question", "Basis", "Decision", False, (), (), status=status
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=99),
        "Candidate",
        analysis=AnalysisSnapshot(UUID(int=2), 0, 0, "a" * 64, (), questions=(question,)),
    )
    assert any(issue.field == "analysis.questions" for issue in validate_model(model).issues)


@pytest.mark.parametrize(("cycle", "resume_version"), [(-1, 0), (0, -1)])
def test_imported_analysis_counters_cannot_be_negative(cycle: int, resume_version: int) -> None:
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=99),
        "Candidate",
        analysis=AnalysisSnapshot(UUID(int=2), cycle, resume_version, "a" * 64, ()),
    )
    assert any(issue.field == "analysis" for issue in validate_model(model).issues)


def test_trusted_construct_api_cannot_skip_business_validation() -> None:
    with pytest.raises(ValidationError, match="content and risk"):
        DecisionResult.model_construct(
            operation_id=UUID(int=1),
            run_id=UUID(int=2),
            question_id=UUID(int=3),
            question_revision=1,
            decision_id=UUID(int=4),
            kind="assumption",
            text="Answer",
            basis="Basis",
            author_id=UUID(int=5),
            author="Architect",
            created_at=datetime(2026, 12, 1, tzinfo=UTC),
            requirement_ids=(),
        )


def test_legacy_copy_api_cannot_skip_business_validation() -> None:
    decision: DecisionResult = DecisionResult.model_validate(answer_payload())
    with pytest.raises(ValidationError, match="content and risk"):
        decision.copy(update={"kind": "assumption"})
