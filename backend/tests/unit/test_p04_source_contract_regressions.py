"""Offline replay of the two saved A failures; no model or source repair."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.clarification_models import ClarificationModel, referenced_requirement
from backend.test_helpers.document_builders import document as build_document
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_requirement_updates import (
    requirements_with_decisions,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
    QuestionCandidate,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ClarificationPayload,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.validation.clarification_validation import (
    validate_clarifications,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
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

RESULTS: Final[Path] = Path(__file__).parents[3] / "docs/technical/evidence/pilot-P04/results"
pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


def saved_failure(label: str) -> tuple[ClarificationContext, ClarificationSet]:
    saved: dict[str, object] = json.loads((RESULTS / f"{label}-A.json").read_text())
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(saved["parsed"])
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        saved["trace"]
    )
    messages: list[str] = TypeAdapter(list[str]).validate_python(traces[-1]["messages"])
    payload: ClarificationPayload = ClarificationPayload.model_validate_json(messages[1])
    requirements: list[RequirementView] = [
        RequirementView(
            id=uuid4(),
            category=item.category,
            original_text=item.original_text or item.normalized_text,
            normalized_text=item.normalized_text,
            sources=[],
        )
        for item in payload.requirements
    ]
    fragments: tuple[ContextFragment, ...] = tuple(
        ContextFragment(
            document.file_id,
            document.version_id,
            document.sha256,
            next(item.fragment_id for item in document.fragments if item.text == source.text),
            next(item.locator for item in document.fragments if item.text == source.text),
            source.text,
            0,
            len(source.text),
        )
        for source in payload.fragments
    )
    for requirement, item in zip(requirements, payload.requirements, strict=True):
        requirement.sources = [
            verify_evidence(
                Evidence(
                    fragment_id=evidence.fragment_id,
                    quote=(
                        evidence.candidate_quote
                        if isinstance(evidence.candidate_quote, str)
                        else fragments[int(evidence.candidate_quote.fragment_id[1:])].text[
                            evidence.candidate_quote.start : evidence.candidate_quote.end
                        ]
                    ),
                ),
                ContextPart("saved", fragments, (), 0),
            )
            for evidence in item.evidence
        ]
    context: ClarificationContext = ClarificationContextBuilder().build_fragments(
        fragments,
        requirements,
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 32768, 6912),
        pipeline_versions=ExtractionPipelineVersions(clarification_prompt_version="clarify-11"),
    )
    response: str = TypeAdapter(str).validate_python(traces[-1]["response"])
    return context, ClarificationSet.model_validate_json(response)


def generator(payload: str) -> StructuredOutputGenerator:
    return StructuredOutputGenerator(
        ClarificationModel(payload),
        GenerationPolicy(1, 10, 0, 1, 0, 12000),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )


@pytest.mark.parametrize("label", ["final", "repeat"])
def test_saved_A_glued_quote_is_still_rejected(label: str) -> None:
    context: ClarificationContext
    payload: ClarificationSet
    context, payload = saved_failure(label)
    with pytest.raises(EvidenceValidationFailure, match="quote_not_in_context"):
        validate_clarifications(payload, context)


@pytest.mark.parametrize("label", ["final", "repeat"])
async def test_initial_selection_binds_each_physical_source_separately(label: str) -> None:
    context: ClarificationContext
    payload: ClarificationSet
    context, payload = saved_failure(label)
    candidate: QuestionCandidate = payload.questions[0]
    selected: dict[str, object] = candidate.model_dump(exclude={"evidence", "requirement_ids"})
    bindings: dict[str, ContextFragment] = source_selection_bindings(context.part)
    selected_ids: set[UUID] = {item.fragment_id for item in context.part.fragments[5:8]}
    selected["subject_fragment_ids"] = [
        alias for alias, item in bindings.items() if item.fragment_id in selected_ids
    ]
    context = replace(
        context,
        pipeline_versions=ExtractionPipelineVersions(clarification_prompt_version="clarify-12"),
    )
    questions: list[ClarificationQuestion] = await ClarificationAgent(
        generator(json.dumps({"questions": [selected]}, ensure_ascii=False))
    ).clarify(context, ExecutionBudget(1, monotonic() + 10, 10, correction_retries=0))
    assert len(questions) == 1
    assert [
        (source.fragment_id, source.quote, source.version_id, source.sha256)
        for source in questions[0].sources
    ] == [
        (str(item.fragment_id), item.text, item.version_id, item.sha256)
        for item in bindings.values()
        if item.fragment_id in selected_ids
    ]


async def test_selection_cannot_attach_PR83_concurrency_answer_to_the_neighboring_outage_norm() -> (
    None
):
    saved: dict[str, object] = json.loads(
        (
            RESULTS.parent.parent / "pilot-P01/rehearsal-2026-12-12/B-question-window.json"
        ).read_text()
    )
    response: ClarificationSet = ClarificationSet.model_validate(saved["modelResponse"])
    payload: ClarificationPayload = ClarificationPayload.model_validate(saved["context"])
    concurrency_text: str = "\n".join(item.text for item in payload.fragments[:2])
    outage_text: str = payload.requirements[-1].normalized_text
    source: ParsedDocument = build_document(uuid4(), concurrency_text + "\n\n" + outage_text)
    source = replace(
        source,
        fragments=(
            DocumentFragment(uuid4(), concurrency_text, SourceLocator(LocatorKind.LINES, 1, 2)),
            DocumentFragment(uuid4(), outage_text, SourceLocator(LocatorKind.LINES, 4, 4)),
        ),
    )
    concurrency: RequirementView = referenced_requirement(source, source.fragments[0])
    outage: RequirementView = referenced_requirement(source, source.fragments[-1])
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [concurrency, outage],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 32768, 6912),
    )
    candidate: dict[str, object] = response.questions[0].model_dump(
        exclude={"evidence", "requirement_ids"}
    )
    candidate["subject_fragment_ids"] = [
        alias
        for alias, item in source_selection_bindings(context.part).items()
        if item.fragment_id == source.fragments[0].fragment_id
    ]
    context = replace(
        context,
        requirement_ids=frozenset({str(outage.id)}),
        pipeline_versions=ExtractionPipelineVersions(clarification_prompt_version="clarify-12"),
    )
    questions: list[ClarificationQuestion] = await ClarificationAgent(
        generator(json.dumps({"questions": [candidate]}))
    ).clarify(
        context,
        ExecutionBudget(1, monotonic() + 10, 10, correction_retries=0),
    )
    assert questions[0].requirement_ids == [concurrency.id]
    decision: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        decision_id=uuid4(),
        question_id=questions[0].id,
        question_revision=1,
        kind="answer",
        text="Подтверждается первый зафиксированный запрос.",
        basis="Решение архитектора",
        author_id=uuid4(),
        author="Архитектор",
        requirement_ids=(concurrency.id,),
        created_at=datetime.now(UTC),
        revision=1,
    )
    updated: list[RequirementView] = requirements_with_decisions(
        [concurrency, outage], questions, [decision]
    )
    assert decision.text in updated[0].normalized_text
    assert updated[1] == outage
