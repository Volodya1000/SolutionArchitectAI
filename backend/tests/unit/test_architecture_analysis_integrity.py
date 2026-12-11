from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import pytest

from solution_architect_ai.domain.architecture.analysis import (
    AnalysisAnswer,
    AnalysisAssumption,
    AnalysisQuestion,
    AnalysisRisk,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Provenance,
)
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.persistence.architecture.codec import decode_model, encode_model


def selected_snapshot_model() -> ArchitectureModel:
    requirement: Requirement = Requirement(
        UUID(int=10), 2, None, RequirementCategory.GAP, "Gap", "Gap", "needs_review"
    )
    question: AnalysisQuestion = AnalysisQuestion(
        UUID(int=20), "gap", 3, "Question", "Basis", "Decision", True, (requirement.id,), ()
    )
    answer: AnalysisAnswer = AnalysisAnswer(
        UUID(int=30),
        UUID(int=40),
        question.id,
        3,
        UUID(int=50),
        "assumption",
        "Answer",
        "Basis",
        UUID(int=60),
        "Architect",
        datetime(2026, 11, 29, tzinfo=UTC),
        (requirement.id,),
        assumption=AnalysisAssumption("Architect", "Review", "Risk", "Mitigation"),
        risk_id=UUID(int=70),
    )
    risk: AnalysisRisk = AnalysisRisk(UUID(int=70), answer.decision_id, "Consequence", "Mitigation")
    snapshot: AnalysisSnapshot = AnalysisSnapshot(
        answer.run_id,
        1,
        2,
        "a" * 64,
        (EntityRevision(requirement.id, 2),),
        questions=(question,),
        answers=(answer,),
        risks=(risk,),
    )
    return ArchitectureModel(
        UUID(int=80), "Workspace", requirements=(requirement,), analysis=snapshot
    )


def test_snapshot_preserves_valid_internal_links() -> None:
    model: ArchitectureModel = selected_snapshot_model()
    assert validate_model(model).valid


@pytest.mark.parametrize("condition", ["missing_question", "question_revision", "missing_risk"])
def test_snapshot_rejects_broken_answer_links(condition: str) -> None:
    model: ArchitectureModel = selected_snapshot_model()
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    expected_field: str
    if condition == "missing_question":
        snapshot = replace(
            snapshot, answers=(replace(snapshot.answers[0], question_id=UUID(int=999)),)
        )
        expected_field = "analysis.answers.question_id"
    elif condition == "question_revision":
        snapshot = replace(snapshot, answers=(replace(snapshot.answers[0], question_revision=2),))
        expected_field = "analysis.answers.question_revision"
    else:
        snapshot = replace(snapshot, answers=(replace(snapshot.answers[0], risk_id=UUID(int=999)),))
        expected_field = "analysis.answers.risk_id"
    assert any(
        issue.field == expected_field
        for issue in validate_model(replace(model, analysis=snapshot)).issues
    )


def test_snapshot_risk_cannot_reference_missing_answer() -> None:
    model: ArchitectureModel = selected_snapshot_model()
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    changed: ArchitectureModel = replace(
        model,
        analysis=replace(snapshot, risks=(replace(snapshot.risks[0], decision_id=UUID(int=999)),)),
    )
    assert any(
        issue.field == "analysis.risks.decision_id" and issue.code == "missing_reference"
        for issue in validate_model(changed).issues
    )


@pytest.mark.parametrize(
    ("requirement_id", "selected_refs"),
    [(UUID(int=999), (EntityRevision(UUID(int=10), 2),)), (UUID(int=10), ())],
)
def test_question_cannot_reference_unselected_requirement(
    requirement_id: UUID, selected_refs: tuple[EntityRevision, ...]
) -> None:
    model: ArchitectureModel = selected_snapshot_model()
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    changed: ArchitectureModel = replace(
        model,
        analysis=replace(
            snapshot,
            requirement_refs=selected_refs,
            questions=(replace(snapshot.questions[0], requirement_ids=(requirement_id,)),),
        ),
    )
    assert any(
        issue.field == "analysis.questions.requirement_ids" and issue.code == "missing_reference"
        for issue in validate_model(changed).issues
    )


def test_snapshot_risk_must_be_associated_with_its_answer() -> None:
    model: ArchitectureModel = selected_snapshot_model()
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    unlinked_risk: AnalysisRisk = replace(snapshot.risks[0], id=UUID(int=71))
    changed: ArchitectureModel = replace(
        model, analysis=replace(snapshot, risks=(*snapshot.risks, unlinked_risk))
    )
    assert any(
        issue.entity_id == unlinked_risk.id
        and issue.field == "analysis.risks.decision_id"
        and issue.code == "association_mismatch"
        for issue in validate_model(changed).issues
    )


def test_initial_snapshot_with_no_questions_or_answers_is_valid() -> None:
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=1), "Empty workspace", analysis=AnalysisSnapshot(UUID(int=2), 0, 0, "b" * 64, ())
    )
    assert validate_model(model).valid


def test_frozen_historical_question_supplies_exact_answer_revision() -> None:
    model: ArchitectureModel = selected_snapshot_model()
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    historical_question: AnalysisQuestion = replace(
        snapshot.questions[0], revision=2, text="Original historical wording"
    )
    changed: ArchitectureModel = replace(
        model,
        analysis=replace(
            snapshot,
            question_history=(historical_question,),
            answers=(replace(snapshot.answers[0], question_revision=2),),
        ),
    )
    assert validate_model(changed).valid
    assert decode_model(encode_model(changed)).model == changed


def test_fact_cannot_replace_requirement_referenced_by_question() -> None:
    model: ArchitectureModel = selected_snapshot_model()
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    fact: ArchitectureObject = ArchitectureObject(
        model.requirements[0].id,
        "Source fact",
        ObjectKind.DATA,
        Provenance("source_fact", "Extraction"),
    )
    changed: ArchitectureModel = replace(
        model, requirements=(), objects=(fact,), analysis=replace(snapshot, requirement_refs=())
    )
    assert any(
        issue.field == "analysis.questions.requirement_ids"
        for issue in validate_model(changed).issues
    )


def test_historical_question_order_is_canonical_by_id_and_revision() -> None:
    model: ArchitectureModel = selected_snapshot_model()
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    first_question: AnalysisQuestion = replace(
        snapshot.questions[0], revision=1, text="First wording"
    )
    second_question: AnalysisQuestion = replace(
        snapshot.questions[0], revision=2, text="Second wording"
    )
    first: ArchitectureModel = replace(
        model, analysis=replace(snapshot, question_history=(first_question, second_question))
    )
    second: ArchitectureModel = replace(
        first, analysis=replace(snapshot, question_history=(second_question, first_question))
    )
    assert encode_model(first) == encode_model(second)
