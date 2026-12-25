import json
from dataclasses import asdict, replace
from pathlib import Path
from time import monotonic
from types import MappingProxyType
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.clarification_models import ClarificationModel
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.selected_questions import (
    subject_requirement_ids,
)
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    humanize_source_labels,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSelection,
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ClarificationPayload,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewPayload,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    AuthorityDecisionReviewSelection,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    HISTORICAL,
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    LocatorView,
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionNeedProof,
    ReviewedQuestionDecision,
)
from solution_architect_ai.domain.documents import DocumentFragment, ParsedDocument
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

SAVED: Final[Path] = (
    Path(__file__).parents[3]
    / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results/authority-primary-B-b72fb99.json"
)
pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


def _saved_components(
    question: ClarificationQuestion, pin: SourceRef, alias: str, response: str
) -> tuple[ReviewedQuestionDecision, ...]:
    selection: AuthorityDecisionReviewSelection = (
        AuthorityDecisionReviewSelection.model_validate_json(response)
    )
    reviews: list[ReviewedQuestionDecision] = []
    for item, need in zip(selection.decisions, selection.needs, strict=True):
        assert item.decision.subject_fragment_ids == [alias]
        component: ClarificationQuestion = ClarificationQuestion.model_validate(
            question.model_dump()
            | {
                "id": uuid4(),
                "gap_key": f"saved:{item.component_index}",
                "text": item.decision.text,
                "basis": item.decision.basis,
                "dependent_decision": item.decision.dependent_decision,
            }
        )
        reviews.append(
            ReviewedQuestionDecision(
                component_index=item.component_index,
                question=component,
                in_scope=item.in_scope,
                premise_supported=item.premise_supported,
                answer_present=item.answer_present,
                design_dependency=item.design_dependency,
                reason=item.reason,
                sources=[pin],
                need=DecisionNeedProof(
                    authority=need.authority,
                    requires_stakeholder_choice=need.requires_stakeholder_choice,
                    minimum_compliant_behavior=need.minimum_compliant_behavior,
                    reason=need.reason,
                ),
            )
        )
    return tuple(reviews)


@pytest.fixture(name="saved_review")
def saved_review_fixture() -> tuple[ClarificationContext, ClarificationQuestion]:
    raw: dict[str, object] = json.loads(SAVED.read_text())
    run: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(raw["run"])
    requirements: list[RequirementView] = TypeAdapter(list[RequirementView]).validate_python(
        run["requirements"]
    )
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    trace: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    messages: list[str] = TypeAdapter(list[str]).validate_python(trace[8]["messages"])
    payload: SourceReviewPayload = SourceReviewPayload.model_validate_json(messages[1])
    alias: str = payload.question.subject_fragment_ids[0]
    text: str = next(item.text for item in payload.fragments if item.fragment_id == alias)
    sources: list[SourceRef] = [
        source
        for requirement in requirements
        for source in requirement.sources
        if text in source.quote
    ]
    assert len(sources) == 1
    pin: SourceRef = SourceRef.model_validate(sources[0].model_dump() | {"quote": text})
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="saved",
        text=payload.question.text,
        basis=payload.question.basis,
        dependent_decision=payload.question.dependent_decision,
        blocking=True,
        sources=[pin],
        requirement_ids=[
            requirement.id for requirement in requirements if sources[0] in requirement.sources
        ],
    )
    profile: ModelProfile = ModelProfile("test", StructuredMode.JSON_TEXT, 12288, 6912, 256)
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    context: ClarificationContext = builder.build_fragments(
        builder.build((document,), requirements, [], [], profile).part.fragments,
        requirements,
        [],
        [],
        profile,
        pipeline_versions=current_extraction_pipeline_versions(),
    )
    return replace(
        context,
        review_components=_saved_components(
            question, pin, alias, TypeAdapter(str).validate_python(trace[8]["response"])
        ),
    ), question


@pytest.fixture(name="saved_storage_review")
def saved_storage_review_fixture(
    saved_review: tuple[ClarificationContext, ClarificationQuestion],
) -> tuple[ClarificationContext, ClarificationQuestion]:
    context: ClarificationContext = replace(saved_review[0], review_components=())
    raw: dict[str, object] = json.loads(SAVED.read_text())
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    trace: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    payload: ClarificationPayload = ClarificationPayload.model_validate_json(
        TypeAdapter(list[str]).validate_python(trace[5]["messages"])[1]
    )
    candidate: QuestionSelection = ClarificationSelection.model_validate_json(
        TypeAdapter(str).validate_python(trace[5]["response"])
    ).questions[0]
    pins: list[SourceRef] = []
    aliases: dict[str, str] = {}
    for alias in candidate.subject_fragment_ids:
        text: str = next(item.text for item in payload.fragments if item.fragment_id == alias)
        parents: list[DocumentFragment] = [
            fragment for fragment in document.fragments if text in fragment.text
        ]
        assert len(parents) == 1
        parent: DocumentFragment = parents[0]
        aliases[alias] = aliases[alias.split(":")[0]] = str(parent.fragment_id)
        pins.append(
            SourceRef(
                file_id=document.file_id,
                version_id=document.version_id,
                sha256=document.sha256,
                fragment_id=str(parent.fragment_id),
                locator=LocatorView.model_validate(asdict(parent.locator)),
                quote=text,
                status=EvidenceStatus.VERIFIED,
                reason=None,
            )
        )
    labels: ClarificationContext = replace(context, source_aliases=MappingProxyType(aliases))
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key=candidate.gap_key,
        text=humanize_source_labels(candidate.text, labels),
        basis=humanize_source_labels(candidate.basis, labels),
        dependent_decision=humanize_source_labels(candidate.dependent_decision, labels),
        blocking=True,
        sources=pins,
        requirement_ids=[UUID(identifier) for identifier in subject_requirement_ids(pins, context)],
    )
    return context, question


async def test_saved_B_frozen_review_fits_the_approved_profile_and_covers_every_source(
    saved_review: tuple[ClarificationContext, ClarificationQuestion],
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = saved_review
    model: ClarificationModel = ClarificationModel("")
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 1800, 1, 128, 2, 600),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    review: ClarificationReview = ClarificationReview(ClarificationAgent(generator))
    windows: list[ClarificationContext] = await review.source_review_windows(
        context, question, ExecutionBudget(128, monotonic() + 1800, 600, correction_retries=2)
    )
    assert windows
    assert {
        str(fragment.fragment_id)
        for window in windows
        for fragment in window.part.fragments
        if window.part.owns_source(str(fragment.fragment_id))
    } == {str(fragment.fragment_id) for fragment in context.part.fragments}
    assert not model.requests


async def test_saved_B_multi_norm_review_fits_without_losing_governing_clauses(
    saved_storage_review: tuple[ClarificationContext, ClarificationQuestion],
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = saved_storage_review
    model: ClarificationModel = ClarificationModel("")
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 1800, 1, 128, 2, 600),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    assert context.pipeline_versions is not None
    legacy: ClarificationContext = replace(
        context,
        pipeline_versions=next(r.versions() for r in HISTORICAL if r.review == "clarify-review-13"),
    )
    with pytest.raises(StructuredGenerationFailure, match="context_too_large"):
        await ClarificationReview(ClarificationAgent(generator)).source_review_windows(
            legacy, question, ExecutionBudget(128, monotonic() + 1800, 600, correction_retries=2)
        )
    windows: list[ClarificationContext] = await ClarificationReview(
        ClarificationAgent(generator)
    ).source_review_windows(
        context, question, ExecutionBudget(128, monotonic() + 1800, 600, correction_retries=2)
    )
    assert windows
    assert {
        str(fragment.fragment_id)
        for window in windows
        for fragment in window.part.fragments
        if window.part.owns_source(str(fragment.fragment_id))
    } == {str(fragment.fragment_id) for fragment in context.part.fragments}
    assert not model.requests
