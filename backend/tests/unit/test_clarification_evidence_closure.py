import json
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

import pytest

from backend.test_helpers.clarification_models import ClarificationModel, referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import (
    ClarificationContextPlanner,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.source_fingerprints import (
    fragment_fingerprints,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_progress import (
    ClarificationReviewProgress,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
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
from solution_architect_ai.domain.documents import (
    DocumentFragment,
    LocatorKind,
    ParsedDocument,
    SourceLocator,
)
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


def planner(model: ClarificationModel | None = None) -> ClarificationContextPlanner:
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model or ClarificationModel('{"questions":[]}'),
        GenerationPolicy(1, 10, 0, 100, 0, 1000),
        LangChainTokenCounter(2, chat_prompt=False),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )
    return ClarificationContextPlanner(generator, 2)


def source_document() -> ParsedDocument:
    fragments: tuple[DocumentFragment, ...] = tuple(
        DocumentFragment(uuid4(), text, SourceLocator(LocatorKind.LINES, index + 1, index + 1))
        for index, text in enumerate(
            (
                "Background A. " * 200,
                "The destination accepts deliveries; automatic retries are not",
                "required. The receipt is durable before acknowledging the delivery.",
                "Background B. " * 200,
                "Retention begins from the business date, not the ingestion date.",
                "Background C. " * 200,
            )
        )
    )
    return replace(
        document(uuid4()), text="\n".join(item.text for item in fragments), fragments=fragments
    )


@pytest.mark.parametrize("cross_document", [False, True])
async def test_selected_requirement_keeps_all_cited_fragments_and_adjacent_continuation(
    cross_document: bool,
) -> None:
    source: ParsedDocument = source_document()
    requirement: RequirementView = referenced_requirement(source, source.fragments[1])
    additional: ParsedDocument = document(uuid4(), "The second document requires signed receipts.")
    requirement.sources.extend(
        referenced_requirement(additional, additional.fragments[0]).sources
        if cross_document
        else referenced_requirement(source, source.fragments[4]).sources
    )
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source, additional) if cross_document else (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 6500, 512),
    )
    windows: list[ClarificationContext] = await planner().plan(original)
    selected: list[ClarificationContext] = [window for window in windows if window.requirement_ids]
    assert selected
    window: ClarificationContext
    for window in selected:
        available: dict[str, str] = {
            item.fragment_id: item.text for item in window.payload.fragments
        }
        assert len(window.payload.requirements[0].evidence) == 2
        assert all(
            isinstance(item.candidate_quote, str)
            and item.candidate_quote in available[item.fragment_id]
            for item in window.payload.requirements[0].evidence
        )
        assert source.fragments[2].text in available.values()


def test_duplicate_context_fragments_have_one_canonical_alias() -> None:
    source: ParsedDocument = source_document()
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source,), [], [], [], ModelProfile("test", StructuredMode.JSON_TEXT, 64000, 512)
    )
    duplicated: ClarificationContext = ClarificationContextBuilder().build_fragments(
        (*original.part.fragments[:3], *original.part.fragments[2:]), [], [], [], original.profile
    )
    assert len(duplicated.part.fragments) == len(source.fragments)
    assert len(set(duplicated.source_aliases.values())) == len(source.fragments)
    assert len({item.fragment_id for item in duplicated.payload.fragments}) == len(source.fragments)


async def test_background_splitting_keeps_complete_small_evidence_and_history_decisions() -> None:
    source: ParsedDocument = source_document()
    source = replace(
        source,
        fragments=(
            replace(source.fragments[0], text="Unrelated background detail. " * 1000),
            *source.fragments[1:],
        ),
    )
    requirement: RequirementView = referenced_requirement(source, source.fragments[1])
    history: list[ClarificationQuestion] = [
        ClarificationQuestion(
            id=uuid4(),
            gap_key=f"prior-{index}",
            text=f"Prior decision {index}. " * 120,
            basis="A saved source decision",
            dependent_decision="A bounded choice",
            blocking=False,
            requirement_ids=[requirement.id],
            sources=requirement.sources,
            status="answered",
        )
        for index in range(3)
    ]
    decisions: list[DecisionResult] = [
        DecisionResult(
            operation_id=uuid4(),
            run_id=uuid4(),
            question_id=question.id,
            question_revision=question.revision,
            decision_id=uuid4(),
            kind="answer",
            text=f"Saved answer {index}",
            basis="User-supplied history",
            author_id=uuid4(),
            author="Test user",
            created_at=datetime(2026, 1, 1, tzinfo=UTC),
            requirement_ids=(requirement.id,),
        )
        for index, question in enumerate(history)
    ]
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        history,
        decisions,
        ModelProfile("test", StructuredMode.JSON_TEXT, 6000, 512),
    )
    context_planner: ClarificationContextPlanner = planner()
    windows: list[ClarificationContext] = await context_planner.plan(original)
    assert len(windows) > 1
    assert any(
        len(window.payload.history) < len(history) for window in windows if window.requirement_ids
    )
    assert {question.id for window in windows for question in window.payload.history} == {
        question.id for question in history
    }
    owned: tuple[ContextFragment, ...] = tuple(
        fragment
        for window in windows
        for fragment in window.part.fragments
        if window.part.owns_source(str(fragment.fragment_id))
    )
    assert len(owned) > len(source.fragments)
    assert len(owned) == len(set(owned))
    assert fragment_fingerprints(owned) == fragment_fingerprints(original.part.fragments)
    progress: ClarificationReviewProgress = ClarificationReviewProgress(original, 0, None)
    for index, window in enumerate(windows):
        assert await context_planner.fits(window)
        assert {decision.question_id for decision in window.payload.decisions} == {
            question.id for question in window.payload.history
        }
        for item in window.payload.requirements:
            available: dict[str, str] = {
                fragment.fragment_id: fragment.text for fragment in window.payload.fragments
            }
            assert item.evidence[0].candidate_quote == source.fragments[1].text
            assert item.evidence[0].candidate_quote in available[item.evidence[0].fragment_id]
        progress.record(index, windows)
        pending: set[str] = {
            str(fragment.fragment_id)
            for remaining in windows[index + 1 :]
            for fragment in remaining.part.fragments
            if remaining.part.owns_source(str(fragment.fragment_id))
        }
        assert progress.coverage.unreviewed_fragment_ids == sorted(pending)
    assert progress.coverage.reviewed_fragments == len(source.fragments)
    assert progress.coverage.reviewed_history == len(history)


async def test_requirement_partition_keeps_each_full_basis_without_duplicate_primary_review() -> (
    None
):
    source: ParsedDocument = document(uuid4(), "The source names the complete delivery rule.")
    requirements: list[RequirementView] = [
        referenced_requirement(source, source.fragments[0]) for _index in range(4)
    ]
    for index, requirement in enumerate(requirements):
        requirement.original_text = requirement.normalized_text = (
            f"Distinct requirement {index}. " * 80
        )
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source,), requirements, [], [], ModelProfile("test", StructuredMode.JSON_TEXT, 6500, 512)
    )
    windows: list[ClarificationContext] = await planner().plan(original)
    assert len(windows) > 1
    assert Counter(
        identifier for window in windows for identifier in window.requirement_ids
    ) == Counter({str(item.id): 1 for item in requirements})
    assert (
        sum(window.part.owns_source(str(source.fragments[0].fragment_id)) for window in windows)
        == 1
    )
    for window in windows:
        assert window.part.fragments[0].text == source.fragments[0].text
        assert all(
            item.evidence[0].candidate_quote == source.fragments[0].text
            for item in window.payload.requirements
        )
        assert await planner().fits(window)


async def test_unfitting_neighbor_is_reported_in_measured_payload_without_inflating_coverage() -> (
    None
):
    source: ParsedDocument = source_document()
    source = replace(
        source,
        fragments=(
            source.fragments[1],
            replace(source.fragments[2], text="Large adjacent context. " * 1000),
        ),
    )
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source,), [requirement], [], [], ModelProfile("test", StructuredMode.JSON_TEXT, 6500, 512)
    )
    context_planner: ClarificationContextPlanner = planner()
    windows: list[ClarificationContext] = await context_planner.plan(original)
    selected: ClarificationContext = next(window for window in windows if window.requirement_ids)
    assert selected.payload.coverage.omitted_neighbor_fragments == 1
    assert (
        json.loads(selected.part.messages[-1].content)["coverage"]["omitted_neighbor_fragments"]
        == 1
    )
    assert len(selected.part.fragments) == 1
    assert fragment_fingerprints(
        tuple(
            item
            for window in windows
            for item in window.part.fragments
            if window.part.owns_source(str(item.fragment_id))
        )
    ) == fragment_fingerprints(original.part.fragments)
    assert all([await context_planner.fits(window) for window in windows])


def test_omitted_history_counts_actual_selected_records_after_document_filtering() -> None:
    first: ParsedDocument = document(uuid4(), "First document rule.")
    second: ParsedDocument = document(uuid4(), "Second document rule.")
    requirements: list[RequirementView] = [
        referenced_requirement(item, item.fragments[0]) for item in (first, second)
    ]
    history: list[ClarificationQuestion] = [
        ClarificationQuestion(
            id=uuid4(),
            gap_key=f"document-{index}",
            text=f"Prior question {index}",
            basis="Supplied fact",
            dependent_decision="A saved choice",
            blocking=False,
            requirement_ids=[requirement.id],
            sources=requirement.sources,
            status="answered",
        )
        for index, requirement in enumerate(requirements)
    ]
    original: ClarificationContext = ClarificationContextBuilder().build(
        (first, second),
        requirements,
        history,
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 12288, 6912, 256),
    )
    selected: ClarificationContext = planner().build(
        original, original.part.fragments[:1], requirements[:1], history
    )
    assert [question.id for question in selected.payload.history] == [history[0].id]
    assert selected.payload.coverage.omitted_history_records == 1
    assert len(selected.history) == 2


async def test_oversized_requirement_reports_mandatory_context_failure_without_generation() -> None:
    source: ParsedDocument = document(uuid4(), "The complete source condition.")
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    requirement.normalized_text = "A very long generated requirement. " * 2000
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 12288, 6912, 256),
    )
    model: ClarificationModel = ClarificationModel('{"questions":[]}')
    with pytest.raises(StructuredGenerationFailure, match="context_too_large") as failure:
        await planner(model).plan(original)
    assert failure.value.diagnostic == "clarification_mandatory_evidence_exceeds_context"
    assert not model.requests


async def test_neighbor_and_evidence_closure_preserve_original_source_order() -> None:
    source: ParsedDocument = source_document()
    source = replace(source, fragments=source.fragments[1:4])
    requirement: RequirementView = referenced_requirement(source, source.fragments[1])
    original: ClarificationContext = ClarificationContextBuilder().build(
        (source,), [requirement], [], [], ModelProfile("test", StructuredMode.JSON_TEXT, 64000, 512)
    )
    windows: list[ClarificationContext] = await planner().source_windows(
        original, original.part.fragments[1:2], [requirement]
    )
    assert len(windows) == 1
    assert [item.text for item in windows[0].payload.fragments] == [
        item.text for item in source.fragments
    ]
    assert [item.context_only for item in windows[0].payload.fragments] == [True, False, True]
    assert windows[0].payload.requirements[0].evidence[0].fragment_id == "f1"
