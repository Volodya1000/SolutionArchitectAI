from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.context.clarifications.clarification_requirement_updates import (
    requirements_with_decisions,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.domain.architecture.analysis import ResolutionAudit
from solution_architect_ai.domain.documents import ParsedDocument


def access_scenario() -> tuple[
    RequirementView, RequirementView, ClarificationQuestion, DecisionResult
]:
    source: ParsedDocument = document(uuid4(), "Retain reports. Access needs clarification.")
    first: RequirementView = referenced_requirement(source, source.fragments[0])
    first.original_text = first.normalized_text = "Retain reports."
    second: RequirementView = referenced_requirement(source, source.fragments[0])
    second.original_text = second.normalized_text = "Access needs clarification."
    question: ClarificationQuestion = ClarificationQuestion(
        id=UUID(int=1),
        gap_key="access",
        revision=2,
        text="Who may access reports?",
        basis="Access is unspecified",
        dependent_decision="Access",
        blocking=True,
        requirement_ids=[second.id],
        sources=second.sources,
        status="answered",
    )
    decision: DecisionResult = DecisionResult(
        operation_id=UUID(int=2),
        run_id=UUID(int=3),
        question_id=question.id,
        question_revision=2,
        decision_id=UUID(int=4),
        kind="answer",
        text="Administrators only.",
        basis="Owner decision",
        author_id=UUID(int=5),
        author="Owner",
        created_at=datetime(2026, 11, 29, tzinfo=UTC),
        requirement_ids=(first.id,),
    )
    return first, second, question, decision


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("decision_state", ["current", "stale", "rejected", "unlinked"])
def test_answer_updates_only_the_current_questions_target_without_mutating_inputs(
    reverse: bool, decision_state: str
) -> None:
    first: RequirementView
    second: RequirementView
    question: ClarificationQuestion
    decision: DecisionResult
    first, second, question, decision = access_scenario()
    if decision_state == "stale":
        decision = decision.model_copy(update={"question_revision": 1})
    elif decision_state == "rejected":
        decision = decision.model_copy(
            update={
                "kind": "assumption",
                "assumption": AssumptionDetails(
                    responsible="Owner",
                    verification_condition="Review",
                    consequences="Access risk",
                    mitigation="Audit",
                ),
                "risk_id": UUID(int=6),
            }
        ).resolve(
            "rejected",
            ResolutionAudit(
                "Not authorized", UUID(int=5), "Owner", datetime(2026, 11, 30, tzinfo=UTC)
            ),
        )
    elif decision_state == "unlinked":
        decision = decision.model_copy(update={"question_id": UUID(int=99)})
    inputs: list[RequirementView] = [second, first] if reverse else [first, second]
    before: list[RequirementView] = [item.model_copy(deep=True) for item in inputs]
    updated: list[RequirementView] = requirements_with_decisions(inputs, [question], [decision])
    actual: dict[UUID, RequirementView] = {item.id: item for item in updated}
    assert [item.id for item in updated] == [item.id for item in inputs]
    assert actual[first.id] == first
    expected: str = "Access needs clarification."
    if decision_state == "current":
        expected += "\n" + "Ответ архитектора: " + "Administrators only."
    assert actual[second.id] == second.model_copy(update={"normalized_text": expected})
    assert actual[second.id].sources == second.sources
    assert inputs == before


def test_multiple_answers_preserve_decision_order_and_separate_each_answer() -> None:
    target: RequirementView
    access: ClarificationQuestion
    answer: DecisionResult
    _, target, access, answer = access_scenario()
    export: ClarificationQuestion = access.model_copy(
        update={"id": UUID(int=7), "gap_key": "export", "text": "Is export allowed?"}
    )
    restriction: DecisionResult = answer.model_copy(
        update={
            "operation_id": UUID(int=8),
            "decision_id": UUID(int=9),
            "question_id": export.id,
            "text": "No export.",
            "created_at": datetime(2026, 11, 30, tzinfo=UTC),
        }
    )
    expected: RequirementView = target.model_copy(
        update={
            "normalized_text": "\n".join(
                (
                    "Access needs clarification.",
                    "Ответ архитектора: " + "Administrators only.",
                    "Ответ архитектора: " + "No export.",
                )
            )
        }
    )
    assert requirements_with_decisions([target], [export, access], [answer, restriction]) == [
        expected
    ]


def test_pending_assumption_is_not_presented_as_a_documentary_fact_in_current_registry() -> None:
    target: RequirementView
    question: ClarificationQuestion
    answer: DecisionResult
    _, target, question, answer = access_scenario()
    assumption: DecisionResult = answer.model_copy(
        update={
            "kind": "assumption",
            "text": "Only administrators may access reports.",
            "assumption": AssumptionDetails(
                responsible="Owner",
                verification_condition="Review authorization policy",
                consequences="Incorrect access",
                mitigation="Restrict access until review",
            ),
            "risk_id": UUID(int=11),
        }
    )

    current: RequirementView = requirements_with_decisions([target], [question], [assumption])[0]

    assert current.normalized_text == (
        "Access needs clarification.\n"
        + "Допущение (не подтверждено): "
        + "Only administrators may access reports."
    )
    assert current.original_text == "Access needs clarification."
    assert current.sources == target.sources


def test_resolved_conflict_labels_source_statement_as_historical_and_keeps_both_origins() -> None:
    target: RequirementView
    question: ClarificationQuestion
    answer: DecisionResult
    _, target, question, answer = access_scenario()
    question.mandatory_conflict = "Two incompatible access policies"
    question.mandatory_conflict_resolved = True
    current: RequirementView = requirements_with_decisions([target], [question], [answer])[0]
    assert current.normalized_text == (
        "Исходное требование (до решения архитектора):\nAccess needs clarification.\n"
        "Ответ архитектора: Administrators only."
    )
    assert current.original_text == target.original_text
    assert current.sources == target.sources
    legacy: RequirementView = requirements_with_decisions(
        [target], [question], [answer], label_provenance=False
    )[0]
    assert legacy.normalized_text == "Access needs clarification.\nAdministrators only."
