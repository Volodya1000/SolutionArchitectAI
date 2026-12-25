import json
from dataclasses import replace
from typing import Final
from uuid import uuid4

import pytest
from pydantic import BaseModel

from backend.test_helpers.prompt_control_cases import reading_context
from backend.test_helpers.prompt_evidence import narrow_answer
from backend.test_helpers.saved_conflict_case import conflict_budget, conflict_generator
from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    check_resume,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import HISTORICAL
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
    ResumeRun,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)

pytestmark: Final = pytest.mark.anyio


class Responses:
    def __init__(self, *answers: str) -> None:
        self.answers: list[str] = list(answers)

    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        return StructuredResponse(self.answers.pop(0), "stop")


def pinned_source(source: SourceRef) -> SourceVersion:
    assert source.version_id is not None
    assert source.sha256 is not None
    return SourceVersion(version_id=source.version_id, sha256=source.sha256)


def resume_result(result: ClarificationReviewResult) -> None:
    view: ClarificationView = ClarificationView(
        run_id=uuid4(),
        history_id=uuid4(),
        questions=result.questions,
        conflict_assessments=result.assessments,
    )
    check_resume(
        view,
        ResumeRun(
            operation_id=uuid4(),
            question_revisions={q.id: q.revision for q in view.questions},
            source_versions=list(
                {
                    (s.version_id, s.sha256): pinned_source(s)
                    for q in view.questions
                    for s in q.sources
                }.values()
            ),
        ),
    )


@pytest.mark.parametrize("historical", [False, True])
async def test_archived_false_required_remains_a_negative_example(*, historical: bool) -> None:
    context: ClarificationContext = (
        replace(
            reading_context(),
            pipeline_versions=next(
                r.versions() for r in HISTORICAL if r.clarification == "clarification-8"
            ),
        )
        if historical
        else reading_context()
    )
    model: Responses = Responses(narrow_answer(14), narrow_answer(15))
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(model))
    ).run(context, conflict_budget())
    assert not model.answers
    (question,) = result.questions
    assert question.blocks_completion
    with pytest.raises(ClarificationConflict, match="blocking_questions_open"):
        resume_result(result)


async def test_architect_verdict_removes_the_false_gate_and_allows_resume() -> None:
    # Synthetic: verifies verdict handling, not the model's semantic judgement.
    model: Responses = Responses(
        narrow_answer(14),
        json.dumps(
            {
                "checks": [
                    {
                        "outcome": "architect",
                        "reason": "Формат остаётся неизвестным; согласование источником не задано.",
                        "evidence_fragment_ids": ["f0:0:58", "f0:58:91"],
                    }
                ]
            }
        ),
    )
    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(conflict_generator(model))
    ).run(reading_context(), conflict_budget())
    assert not model.answers
    assert result.questions == []
    assert result.coverage.complete
    resume_result(result)
