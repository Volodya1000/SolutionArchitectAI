from datetime import UTC, datetime
from uuid import uuid4

import pytest

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    validate_source_review,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    SourceReviewVerdict,
)
from solution_architect_ai.domain.documents import ParsedDocument


def test_recorded_answer_does_not_itself_resolve_a_mandatory_conflict() -> None:
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="retention",
        text="Как устранить противоречие?",
        basis="Хранить минимум 30 дней / удалить через 7",
        dependent_decision="Хранение",
        blocking=True,
        requirement_ids=[uuid4()],
        sources=[],
        status="answered",
        mandatory_conflict="Хранить минимум 30 дней / удалить через 7",
    )
    assert question.blocks_completion


@pytest.mark.parametrize("repetitions", [1, 2])
def test_current_factual_correction_is_reviewable_after_reopening_without_history_fingerprints(
    repetitions: int,
) -> None:
    source: ParsedDocument = document(uuid4())
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="retention",
        revision=2,
        text="Как устранить противоречие?",
        basis="Обязательное правило",
        previous_basis="Прежнее решение не устранило конфликт",
        dependent_decision="Хранение",
        blocking=True,
        requirement_ids=[requirement.id],
        sources=requirement.sources,
        status="answered",
        mandatory_conflict="Хранить минимум 30 дней",
    )
    current: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        question_id=question.id,
        question_revision=2,
        decision_id=uuid4(),
        kind="answer",
        text="Хранить минимум 30 дней",
        basis="Исправление",
        author_id=uuid4(),
        author="Архитектор",
        created_at=datetime.now(UTC),
        requirement_ids=(requirement.id,),
    )
    previous: DecisionResult = current.model_copy(
        update={"decision_id": uuid4(), "question_revision": 1}
    )
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [question],
        [previous, current],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16000, 512),
    )
    verdict: SourceReviewVerdict = SourceReviewVerdict(
        resolved=True,
        reason="Требование исправлено",
        answer_decision_ids=[current.decision_id] * repetitions,
    )
    validate_source_review(verdict, context, question)
    assert verdict.answer_decision_ids == [current.decision_id]
    with pytest.raises(ValueError, match=r"unavailable|rejected"):
        validate_source_review(
            verdict.model_copy(update={"answer_decision_ids": [previous.decision_id]}),
            context,
            question,
        )
