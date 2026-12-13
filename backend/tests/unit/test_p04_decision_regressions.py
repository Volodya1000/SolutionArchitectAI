"""Saved negative reviews exercise per-decision policy, not prompt vocabulary."""

import json
from pathlib import Path
from typing import Final

import pytest
from pydantic import TypeAdapter

from solution_architect_ai.application.internal.context.clarifications.decision_review_merge import (
    retain_necessary_decisions,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    AuthorityDecisionReassessmentSelection,
    AuthorityDecisionReviewSelection,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionNeedProof,
    DecisionReviewVerdict,
    QuestionReviewSelection,
    ReviewedQuestionDecision,
)

RESULTS: Final[Path] = Path(__file__).parents[3] / "docs/technical/evidence/pilot-P04/results"


def saved_questions(label: str) -> list[ClarificationQuestion]:
    saved: dict[str, object] = json.loads((RESULTS / f"{label}.json").read_text())
    view: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(
        saved["clarifications"]
    )
    return TypeAdapter(list[ClarificationQuestion]).validate_python(view["questions"])


def assessed(
    question: ClarificationQuestion,
    *,
    component: int = 0,
    in_scope: bool = True,
    premise_supported: bool = True,
    answer_present: bool = False,
    needed: bool = True,
) -> ReviewedQuestionDecision:
    return ReviewedQuestionDecision(
        component_index=component,
        question=question,
        in_scope=in_scope,
        premise_supported=premise_supported,
        answer_present=answer_present,
        design_dependency="blocking" if needed else "none",
        reason="Оценка отдельного решения по сохранённым исходным нормам.",
        sources=question.sources,
    )


def verdict(*reviews: ReviewedQuestionDecision) -> DecisionReviewVerdict:
    return DecisionReviewVerdict(
        resolved=False, reason="Проверены все независимые решения.", decisions=list(reviews)
    )


def test_saved_B_mixed_verdict_cannot_carry_excluded_notifications() -> None:
    question: ClarificationQuestion = saved_questions("final-B")[0]
    source: dict[str, object] = json.loads((RESULTS / "final-B.json").read_text())
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        source["trace"]
    )
    historical: QuestionReviewSelection = QuestionReviewSelection.model_validate_json(
        TypeAdapter(str).validate_python(
            next(
                trace["response"]
                for trace in traces
                if trace["schema"] == "QuestionReviewSelection"
            )
        )
    )
    assert historical.blocking_justified
    assert historical.relevance == "business_decision"
    before: str = question.model_dump_json()
    cancellation: ClarificationQuestion = question.model_copy(deep=True)
    cancellation.text = question.text.split("?")[0] + "?"
    notification: ClarificationQuestion = question.model_copy(deep=True)
    notification.text = question.text.split("?")[1].strip() + "?"
    kept: list[ClarificationQuestion] = retain_necessary_decisions(
        [
            verdict(
                assessed(cancellation, needed=False),
                assessed(notification, component=1, in_scope=False),
            )
        ]
    )
    assert len(kept) == 0
    assert question.model_dump_json() == before


def test_saved_B_batch_premise_cannot_create_a_blocker() -> None:
    question: ClarificationQuestion = saved_questions("final-B")[1]
    assert (
        len(retain_necessary_decisions([verdict(assessed(question, premise_supported=False))])) == 0
    )


@pytest.mark.parametrize(
    ("index", "premise_supported", "answer_present"), [(1, False, False), (1, True, True)]
)
def test_saved_C_expiry_cannot_assume_a_choice_or_repeat_the_defined_action(
    index: int,
    premise_supported: bool,
    answer_present: bool,
) -> None:
    question: ClarificationQuestion = saved_questions("repeat-C")[index]
    assert (
        len(
            retain_necessary_decisions(
                [
                    verdict(
                        assessed(
                            question,
                            premise_supported=premise_supported,
                            answer_present=answer_present,
                        )
                    )
                ]
            )
        )
        == 0
    )


def test_real_external_write_failure_decision_stays_blocking_with_its_own_norm() -> None:
    question: ClarificationQuestion = saved_questions("repeat-C")[0]
    kept: list[ClarificationQuestion] = retain_necessary_decisions([verdict(assessed(question))])
    assert len(kept) == 1
    assert kept[0].blocking
    assert kept[0].text == question.text
    assert kept[0].requirement_ids == question.requirement_ids
    assert kept[0].sources == question.sources


def test_one_answer_in_full_context_removes_the_same_decision_from_all_windows() -> None:
    question: ClarificationQuestion = saved_questions("repeat-C")[1]
    assert (
        len(
            retain_necessary_decisions(
                [
                    verdict(assessed(question)),
                    verdict(assessed(question, answer_present=True)),
                ]
            )
        )
        == 0
    )


@pytest.mark.parametrize("index", [0, 1])
def test_saved_B_architect_owned_storage_and_arbitration_cannot_become_stakeholder_blockers(
    index: int,
) -> None:
    path: Path = RESULTS.parent / "continuation-2026-12-13/results/metadata-primary-B-3b438f4.json"
    saved: dict[str, object] = json.loads(path.read_text())
    view: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(
        saved["clarifications"]
    )
    questions: list[ClarificationQuestion] = TypeAdapter(
        list[ClarificationQuestion]
    ).validate_python(view["questions"])
    review: ReviewedQuestionDecision = assessed(questions[index])
    review.need = DecisionNeedProof(
        authority="architect",
        requires_stakeholder_choice=False,
        minimum_compliant_behavior=(
            "Own booking persistence; read-only room catalog."
            if index == 0
            else "Confirm one concurrent request; return conflict and current availability to the other."
        ),
        reason="The stated outcome is complete; choosing an implementation does not require adding a stakeholder rule.",
    )
    assert not retain_necessary_decisions([verdict(review)])


def test_saved_failure_policy_survives_contradictory_reassessment() -> None:
    path: Path = RESULTS.parent / "continuation-2026-12-13/results/owned-repeat-C-99b91a5.json"
    raw: dict[str, object] = json.loads(path.read_text())
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    first: AuthorityDecisionReviewSelection = AuthorityDecisionReviewSelection.model_validate_json(
        TypeAdapter(str).validate_python(traces[8]["response"])
    )
    last: AuthorityDecisionReassessmentSelection = (
        AuthorityDecisionReassessmentSelection.model_validate_json(
            TypeAdapter(str).validate_python(traces[11]["response"])
        )
    )
    question: ClarificationQuestion = saved_questions("repeat-C")[0]
    reviews: list[DecisionReviewVerdict] = []
    for item, proof in ((first.decisions[0], first.needs[0]), (last.assessments[0], last.needs[0])):
        reviews.append(
            verdict(
                ReviewedQuestionDecision(
                    component_index=item.component_index,
                    question=question,
                    sources=question.sources,
                    reason=item.reason,
                    in_scope=item.in_scope,
                    premise_supported=item.premise_supported,
                    answer_present=item.answer_present,
                    design_dependency=item.design_dependency,
                    need=proof,
                )
            )
        )
    kept: list[ClarificationQuestion] = retain_necessary_decisions(reviews)
    assert len(kept) == 1
    assert kept[0].blocking
    assert kept[0].sources == question.sources
    assert first.decisions[0].reason in kept[0].basis
