"""Replay authentic initial question responses; planning makes no new model calls."""

import json
from collections import deque
from dataclasses import dataclass, replace
from pathlib import Path
from time import monotonic
from typing import Final

import pytest
from pydantic import BaseModel, TypeAdapter

from backend.test_helpers.clarification_models import ClarificationModel
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import (
    ClarificationContextPlanner,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.conflict_agent_models import (
    ConflictAssessmentPayload,
    ConflictAssessmentSelection,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_conflict_review import (
    ClarificationConflictReview,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_progress import (
    ClarificationReviewProgress,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    StructuredModel,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

SAVED: Final[Path] = (
    Path(__file__).parents[3] / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results"
)
pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


class SavedQuestionsModel(ClarificationModel):
    def __init__(self, responses: list[str]) -> None:
        super().__init__("")
        self.responses: deque[str] = deque(responses)

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        assert schema == ClarificationSelection
        self.payload = self.responses.popleft()
        return await super().invoke(request, schema)


@dataclass(frozen=True)
class SavedCase:
    context: ClarificationContext
    model: SavedQuestionsModel
    review: ClarificationReview
    budget: ExecutionBudget
    questions: list[ClarificationQuestion]


def original_context(raw: dict[str, object]) -> ClarificationContext:
    run: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(raw["run"])
    requirements: list[RequirementView] = TypeAdapter(list[RequirementView]).validate_python(
        run["requirements"]
    )
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    profile: ModelProfile = ModelProfile("test", StructuredMode.JSON_TEXT, 12288, 6912, 256)
    return builder.build_fragments(
        builder.build((document,), requirements, [], [], profile).part.fragments,
        requirements,
        [],
        [],
        profile,
        pipeline_versions=current_extraction_pipeline_versions(),
    )


async def replay_questions(label: str) -> SavedCase:
    raw: dict[str, object] = json.loads((SAVED / f"{label}-a00f45a.json").read_text())
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    context: ClarificationContext = original_context(raw)
    model: SavedQuestionsModel = SavedQuestionsModel(
        [
            TypeAdapter(str).validate_python(e["response"])
            for e in traces
            if e["schema"] == "ClarificationSelection"
        ]
    )
    generator: StructuredOutputGenerator = structured_generator(model)
    review: ClarificationReview = ClarificationReview(ClarificationAgent(generator))
    budget: ExecutionBudget = ExecutionBudget(128, monotonic() + 1800, 600, correction_retries=2)
    windows: list[ClarificationContext] = await ClarificationContextPlanner(
        generator, 2, response_schema=ClarificationSelection
    ).plan(context)
    questions: list[ClarificationQuestion] = await review.collect_questions(
        windows, budget, ClarificationReviewProgress(context, 0, None)
    )
    assert not model.responses
    return SavedCase(context, model, review, budget, questions)


def structured_generator(model: StructuredModel) -> StructuredOutputGenerator:
    return StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 1800, 0, 128, 0, 5120),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )


class ConfirmSavedConflictModel:
    def __init__(self, sources: list[SourceRef]) -> None:
        self.sources: list[SourceRef] = sources
        self.requests: list[StructuredRequest] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        assert schema in (ConflictAssessmentVerdict, ConflictAssessmentSelection)
        self.requests.append(request)
        payload: ConflictAssessmentPayload = ConflictAssessmentPayload.model_validate_json(
            request.messages[1].content
        )
        evidence: list[Evidence] = [
            Evidence(fragment_id=fragment.fragment_id, quote=source.quote)
            for source in self.sources
            for fragment in payload.fragments
            if source.quote in fragment.text
        ]
        verdict: ConflictAssessmentVerdict = ConflictAssessmentVerdict(
            status="confirmed" if len(evidence) == len(self.sources) else "candidate",
            reason="Две исходные обязательные нормы задают разные сроки одного резерва."
            if len(evidence) == len(self.sources)
            else "Недостаточно оснований: контекст фрагмента неполный.",
            evidence=evidence,
        )
        if schema == ConflictAssessmentSelection:
            return StructuredResponse(
                ConflictAssessmentSelection(
                    status=verdict.status,
                    reason=verdict.reason,
                    evidence_fragment_ids=[item.fragment_id for item in evidence],
                ).model_dump_json(),
                "stop",
            )
        return StructuredResponse(verdict.model_dump_json(), "stop")


async def test_saved_C_conflict_is_assessed_even_when_extraction_has_no_contradiction_row() -> None:
    case: SavedCase = await replay_questions("compact-primary-C")
    candidates: list[ClarificationQuestion] = [
        question for question in case.questions if len(question.requirement_ids) > 1
    ]
    assert len(candidates) == 1
    assert all(requirement.category != "contradiction" for requirement in case.context.requirements)
    context: ClarificationContext = replace(case.context, history=tuple(candidates))
    model: ConfirmSavedConflictModel = ConfirmSavedConflictModel(candidates[0].sources)
    assessments: list[ConflictAssessment] = await ClarificationConflictReview(
        structured_generator(model), None
    ).run(
        context,
        [context],
        case.budget,
        ClarificationReviewProgress(context, case.budget.requests, None),
    )
    assert len(assessments) == 1
    assert assessments[0].status == "confirmed"
    assert {source.model_dump_json() for source in assessments[0].sources} == {
        source.model_dump_json() for source in candidates[0].sources
    }
    assert len(model.requests) == 1


async def test_every_saved_A_question_fits_with_its_full_governing_sources() -> None:
    case: SavedCase = await replay_questions("compact-primary-A")
    requests: int = len(case.model.requests)
    assert case.questions
    for question in case.questions:
        try:
            windows: list[ClarificationContext] = await case.review.source_review_windows(
                case.context, question, case.budget
            )
        except StructuredGenerationFailure as error:
            error.add_note(f"Saved question: {question.text}; norm IDs: {question.requirement_ids}")
            raise
        assert windows, question.text
        assert {
            str(fragment.fragment_id)
            for window in windows
            for fragment in window.part.fragments
            if window.part.owns_source(str(fragment.fragment_id))
        } == {str(fragment.fragment_id) for fragment in case.context.part.fragments}
    assert len(case.model.requests) == requests
