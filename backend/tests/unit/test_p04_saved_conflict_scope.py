from typing import Final
from uuid import uuid4

import pytest

from backend.test_helpers.clarification_models import ClarificationModel
from backend.test_helpers.saved_conflict_case import (
    SavedConflictResponse,
    conflict_budget,
    conflict_generator,
    saved_candidate,
    saved_conflict_context,
)
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.agents.conflict_assessment_agent import (
    ConflictAssessmentAgent,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_progress import (
    ClarificationReviewProgress,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


async def test_saved_C_does_not_confirm_other_conflict_for_issue_api_candidate() -> None:
    context: ClarificationContext = saved_conflict_context()
    candidate: RequirementView = saved_candidate(context, ["f4:59:149", "f12"])
    with pytest.raises(StructuredGenerationFailure) as raised:
        await ConflictAssessmentAgent(conflict_generator(SavedConflictResponse(5))).assess(
            candidate, context, conflict_budget()
        )
    assert raised.value.reason == "schema_invalid"
    assert raised.value.retryable
    assert "candidate" in (raised.value.diagnostic or "")


async def test_saved_C_evidence_uses_offered_ranges_instead_of_rewritten_quote() -> None:
    context: ClarificationContext = saved_conflict_context()
    candidate: RequirementView = saved_candidate(context, ["f11", "f19:0:100"])
    first: ConflictAssessmentVerdict = await ConflictAssessmentAgent(
        conflict_generator(SavedConflictResponse(4))
    ).assess(candidate, context, conflict_budget())
    second: ConflictAssessmentVerdict = await ConflictAssessmentAgent(
        conflict_generator(SavedConflictResponse(6))
    ).assess(candidate, context, conflict_budget())
    assert first.status == second.status == "confirmed"
    assert first.evidence == second.evidence
    assert [item.quote for item in first.evidence] == [
        "Резерв действует 24 часа \u0441 момента подтверждения.",
        "Если ноутбук не получен в течение 48 часов после подтверждения, склад автоматически снимает резерв. ",
    ]


async def test_confirmed_basis_does_not_bypass_question_premise_review() -> None:
    context: ClarificationContext = saved_conflict_context()
    candidate: RequirementView = saved_candidate(context, ["f11", "f19:0:100"])
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="expiry",
        text="Как автоматически снять резерв через выбранные 24 часа?",
        basis="Два исходных срока",
        dependent_decision="Срок снятия",
        blocking=True,
        requirement_ids=[candidate.id],
        sources=candidate.sources,
        mandatory_conflict="Подтверждено наличие разных сроков",
    )
    model: ClarificationModel = ClarificationModel(
        '{"resolved":false,"reason":"Срок ещё не выбран","evidence_fragment_ids":["f11","f19:0:100"],"answer_decision_ids":[],"decisions":[{"component_index":0,"decision":{"gap_key":"expiry","text":"Как автоматически снять резерв через выбранные 24 часа?","basis":"Два исходных срока","dependent_decision":"Срок снятия","blocking":true,"subject_fragment_ids":["f11","f19:0:100"]},"in_scope":true,"premise_supported":false,"answer_present":false,"design_dependency":"none","reason":"Срок ещё не выбран","evidence_fragment_ids":["f11","f19:0:100"]}],"needs":[{"component_index":0,"authority":"stakeholder","requires_stakeholder_choice":false,"minimum_compliant_behavior":"Сначала выбрать исходный срок","reason":"Нельзя предполагать выбор"}]}'
    )
    review: ClarificationReview = ClarificationReview(ClarificationAgent(conflict_generator(model)))
    budget: ExecutionBudget = conflict_budget()
    retained: list[ClarificationQuestion] = await review.review_decisions(
        context, [question], budget, ClarificationReviewProgress(context, 0, None)
    )
    assert retained == []
    assert len(model.requests) == 1
