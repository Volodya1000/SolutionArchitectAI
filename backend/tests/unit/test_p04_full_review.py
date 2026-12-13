from dataclasses import replace
from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.clarification_models import ClarificationModel
from backend.test_helpers.saved_conflict_case import (
    conflict_budget,
    conflict_generator,
    saved_candidate,
    saved_conflict_context,
)
from solution_architect_ai.application.internal.agents.clarification_agent import (
    ClarificationAgent,
    map_clarification_questions,
)
from solution_architect_ai.application.internal.agents.conflict_assessment_agent import (
    ConflictAssessmentAgent,
)
from solution_architect_ai.application.internal.context.clarifications.decision_review_merge import (
    retain_necessary_decisions,
)
from solution_architect_ai.application.internal.context.clarifications.question_conflict_candidates import (
    question_conflict_candidates,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    bind_question_selection,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
    QuestionCandidate,
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.conflict_agent_models import (
    ConflictAssessmentPayload,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    DecisionChecks,
)
from solution_architect_ai.application.internal.validation.decision_checks import bind_checks
from solution_architect_ai.application.internal.validation.validation_errors import (
    DecisionReviewValidationFailure,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionReviewVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


def question(context: ClarificationContext, aliases: list[str]) -> ClarificationQuestion:
    candidate: QuestionCandidate = bind_question_selection(
        QuestionSelection(
            gap_key="policy",
            text="Когда считать передачу завершённой?",
            basis="Есть внешняя запись",
            blocking=True,
            dependent_decision="Момент подтверждения",
            subject_fragment_ids=aliases,
        ),
        context,
    )
    return map_clarification_questions(ClarificationSet(questions=[candidate]), context)[0]


def assessment(outcome: str, ids: list[str]) -> DecisionChecks:
    return DecisionChecks.model_validate(
        {
            "checks": [
                {
                    "outcome": outcome,
                    "reason": "Проверена исходная норма",
                    "evidence_fragment_ids": ids,
                }
            ]
        }
    )


def test_compact_contract_forbids_parallel_obligation_claims_and_ungrounded_removal() -> None:
    for field in (
        "resolved",
        "answer_present",
        "authority",
        "in_scope",
        "premise_supported",
        "design_dependency",
        "requires_stakeholder_choice",
        "blocking",
    ):
        with pytest.raises(ValidationError, match=field):
            DecisionChecks.model_validate(
                {
                    "checks": [
                        {
                            "outcome": "architect",
                            "reason": "Доступен выбор",
                            "evidence_fragment_ids": ["f1"],
                            field: True,
                        }
                    ]
                }
            )
    for outcome in ("answered", "refuted", "out_of_scope", "architect"):
        with pytest.raises(ValidationError, match="grounds"):
            assessment(outcome, [])


def test_independent_question_survives_uncertainty_but_not_a_grounded_answer() -> None:
    context: ClarificationContext = saved_conflict_context()
    subject: ClarificationQuestion = question(context, ["f12", "f13", "f14"])
    necessary: DecisionReviewVerdict = bind_checks(
        assessment("required", ["f14"]), context, subject
    )
    uncertain: DecisionReviewVerdict = bind_checks(assessment("uncertain", []), context, subject)
    assert retain_necessary_decisions([necessary, uncertain])[0].blocking
    assert retain_necessary_decisions([uncertain])[0].id == subject.id
    assert not retain_necessary_decisions(
        [necessary, bind_checks(assessment("answered", ["f14"]), context, subject)]
    )
    assert not retain_necessary_decisions(
        [bind_checks(assessment("architect", ["f13"]), context, subject)]
    )
    with pytest.raises(DecisionReviewValidationFailure, match="subject"):
        bind_checks(assessment("answered", ["f11"]), context, subject)
    with pytest.raises(DecisionReviewValidationFailure, match="subject"):
        bind_checks(
            DecisionChecks.model_validate(
                {
                    "checks": [
                        {
                            "outcome": "answered",
                            "evidence_fragment_ids": [],
                            "reason": "Выбор сделан",
                            "answer_decision_ids": [uuid4()],
                        }
                    ]
                }
            ),
            context,
            subject,
        )


async def test_full_review_uses_one_window_and_does_not_promote_complementary_sources() -> None:
    context: ClarificationContext = replace(
        saved_conflict_context(),
        profile=ModelProfile("test", StructuredMode.JSON_TEXT, 1048576, 16384, 512, 32768, False),
    )
    subject: ClarificationQuestion = question(context, ["f4:59:149", "f12", "f13", "f14"])
    assert len(subject.requirement_ids) > 1
    assert not question_conflict_candidates(context, [subject], set())
    conflict: ClarificationQuestion = question(context, ["f11", "f19:0:100"])
    assert (
        len(
            question_conflict_candidates(
                context, [subject, conflict], set(), disputed=frozenset({conflict.id})
            )
        )
        == 1
    )
    model: ClarificationModel = ClarificationModel(
        assessment("required", ["f14"]).model_dump_json()
    )
    review: ClarificationReview = ClarificationReview(ClarificationAgent(conflict_generator(model)))
    windows: list[ClarificationContext] = await review.source_review_windows(
        context, subject, conflict_budget()
    )
    assert [item.part.fragments for item in windows] == [context.part.fragments]


def test_conflict_request_includes_applicable_choice_after_rebinding() -> None:
    context: ClarificationContext = saved_conflict_context()
    subject: ClarificationQuestion = question(context, ["f11", "f19:0:100"])
    subject.status = "answered"
    decision: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        decision_id=uuid4(),
        question_id=subject.id,
        question_revision=subject.revision,
        kind="answer",
        text="Первая норма заменяет вторую.",
        basis="Согласовано",
        author_id=uuid4(),
        author="Заказчик",
        requirement_ids=tuple(subject.requirement_ids),
        created_at=datetime.now(UTC),
        revision=1,
    )
    context = replace(context, history=(subject,), decisions=(decision,))
    request: StructuredRequest = ConflictAssessmentAgent.request(
        saved_candidate(context, ["f11", "f19:0:100"]), context
    )
    payload: ConflictAssessmentPayload = ConflictAssessmentPayload.model_validate_json(
        request.messages[1].content
    )
    assert [(item.decision_id, item.text) for item in payload.decisions] == [
        (decision.decision_id, decision.text)
    ]
    response: DecisionChecks = DecisionChecks.model_validate(
        {
            "checks": [
                {
                    "outcome": "answered",
                    "evidence_fragment_ids": [],
                    "reason": "Действует первая норма",
                    "answer_decision_ids": [decision.decision_id],
                }
            ]
        }
    )
    assert bind_checks(response, context, subject).resolved
    with pytest.raises(DecisionReviewValidationFailure, match="subject"):
        bind_checks(response, context, question(context, ["f14"]))
