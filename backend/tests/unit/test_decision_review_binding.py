import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Final
from uuid import uuid4

import pytest
from pydantic import BaseModel

from backend.test_helpers.clarification_models import ClarificationModel, referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.agents.clarification_evidence_agent import (
    ClarificationEvidenceAgent,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_history_matcher import (
    ClarificationHistoryMatcher,
)
from solution_architect_ai.application.internal.context.clarifications.decision_review_merge import (
    retain_necessary_decisions,
)
from solution_architect_ai.application.internal.context.clarifications.question_review_context import (
    with_question_sources,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.source_fingerprints import (
    fragment_fingerprints,
    requirement_fingerprint,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewPayload,
)
from solution_architect_ai.application.internal.models.decision_review_selection import (
    AuthorityDecisionReassessmentSelection,
    AuthorityDecisionReviewSelection,
    DecisionAssessmentSelection,
    DecisionEvidenceAssessment,
    DecisionNeedAssessment,
    DecisionReassessmentSelection,
    DecisionReviewSelection,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.validation.clarification_review_validation import (
    validate_source_review,
)
from solution_architect_ai.application.internal.validation.decision_review import (
    bind_decision_reassessment,
    bind_decision_review,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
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
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    DecisionReviewVerdict,
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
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


def review_context() -> tuple[ClarificationContext, ClarificationQuestion]:
    source: ParsedDocument = document(
        uuid4(),
        "Confirm only after the external service accepts the request.\n\nRead only catalog.",
    )
    source = replace(
        source,
        fragments=(
            DocumentFragment(
                uuid4(),
                "Confirm only after the external service accepts the request.",
                SourceLocator(LocatorKind.LINES, 1, 1, "Operations"),
            ),
            DocumentFragment(
                uuid4(), "Read only catalog.", SourceLocator(LocatorKind.LINES, 3, 3, "Catalog")
            ),
        ),
    )
    requirements: list[RequirementView] = [
        referenced_requirement(source, fragment) for fragment in source.fragments
    ]
    context: ClarificationContext = ClarificationContextBuilder().build_fragments(
        ClarificationContextBuilder()
        .build(
            (source,),
            requirements,
            [],
            [],
            ModelProfile("test", StructuredMode.JSON_TEXT, 32768, 6912),
        )
        .part.fragments,
        requirements,
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 32768, 6912),
        pipeline_versions=current_extraction_pipeline_versions(),
    )
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="failure",
        text="Can a request be confirmed when the service fails?",
        basis="The external acknowledgement controls confirmation.",
        dependent_decision="Commit policy",
        blocking=True,
        requirement_ids=[requirements[0].id],
        sources=requirements[0].sources,
        source_fingerprints=fragment_fingerprints(context.part.fragments),
        requirement_fingerprints={requirements[0].id: requirement_fingerprint(requirements[0])},
    )
    return context, question


def need_proofs(indices: list[int]) -> list[DecisionNeedAssessment]:
    return [
        DecisionNeedAssessment(
            component_index=index,
            authority="external_contract",
            requires_stakeholder_choice=True,
            minimum_compliant_behavior="Hold the transition unconfirmed until the external acknowledgement.",
            reason="The external contract must establish commitment and failure outcomes.",
        )
        for index in indices
    ]


def review_selection() -> DecisionReviewSelection:
    return AuthorityDecisionReviewSelection(
        needs=need_proofs([0]),
        resolved=False,
        reason="The acknowledgement policy is needed.",
        evidence_fragment_ids=[],
        answer_decision_ids=[],
        decisions=[
            DecisionAssessmentSelection(
                component_index=0,
                decision=QuestionSelection(
                    gap_key="failure",
                    text="What happens if confirmation is not acknowledged?",
                    basis="Acknowledgement controls the state.",
                    dependent_decision="Commit policy",
                    blocking=True,
                    subject_fragment_ids=["f0"],
                ),
                in_scope=True,
                premise_supported=True,
                answer_present=False,
                design_dependency="blocking",
                reason="The state cannot be committed without a policy.",
                evidence_fragment_ids=["f0"],
            )
        ],
    )


async def test_current_review_binds_a_decision_to_its_own_norm_and_checks_cached_identity() -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    model: ClarificationModel = ClarificationModel(review_selection().model_dump_json())
    agent: ClarificationEvidenceAgent = ClarificationEvidenceAgent(
        StructuredOutputGenerator(
            model,
            GenerationPolicy(1, 10, 0, 1, 0, 12000),
            LangChainTokenCounter(2, chat_prompt=False),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        )
    )
    result: SourceReviewVerdict = await agent.review(
        question, context, ExecutionBudget(1, monotonic() + 10, 10, correction_retries=0)
    )
    assert isinstance(result, DecisionReviewVerdict)
    kept: list[ClarificationQuestion] = retain_necessary_decisions([result])
    assert len(kept) == 1
    assert kept[0].requirement_ids == [context.requirements[0].id]
    assert kept[0].sources == context.requirements[0].sources
    assert kept[0].blocking
    assert len(model.requests) == 1
    result.decisions[0].question.requirement_ids = [context.requirements[1].id]
    with pytest.raises(EvidenceValidationFailure, match="do not own"):
        validate_source_review(result, context, question)


@pytest.mark.parametrize("field", ["subject", "grounds"])
async def test_unavailable_decision_selection_is_rejected_without_quote_repair(field: str) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    selection: DecisionReviewSelection = review_selection()
    if field == "subject":
        selection.decisions[0].decision.subject_fragment_ids = ["f999"]
    else:
        selection.decisions[0].evidence_fragment_ids = ["f999"]
    agent: ClarificationEvidenceAgent = ClarificationEvidenceAgent(
        StructuredOutputGenerator(
            ClarificationModel(selection.model_dump_json()),
            GenerationPolicy(1, 10, 0, 1, 0, 12000),
            LangChainTokenCounter(2, chat_prompt=False),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        )
    )
    with pytest.raises(StructuredGenerationFailure, match="evidence_invalid"):
        await agent.review(
            question, context, ExecutionBudget(1, monotonic() + 10, 10, correction_retries=0)
        )


def test_every_review_window_keeps_the_subject_norm_even_when_the_partition_is_elsewhere() -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    partial: ClarificationContext = replace(
        context,
        part=replace(context.part, fragments=context.part.fragments[1:]),
        all_fragments=context.part.fragments,
    )
    complete: ClarificationContext = with_question_sources(partial, question)
    assert complete.part.fragments == context.part.fragments
    assert set(complete.source_aliases) == {"f0", "f1"}


def test_review_expands_a_prefix_citation_to_the_complete_governing_norm_without_borrowing_another_norm() -> (
    None
):
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    question.sources = [source.model_copy(deep=True) for source in question.sources]
    question.sources[0].quote = question.sources[0].quote[:20]
    partial: ClarificationContext = replace(
        context,
        part=replace(
            context.part,
            fragments=(
                replace(context.part.fragments[0], text=context.part.fragments[0].text[:20]),
            ),
        ),
        all_fragments=context.part.fragments,
    )
    complete: ClarificationContext = with_question_sources(partial, question)
    assert complete.part.fragments == (context.part.fragments[0],)
    assert context.part.fragments[1] not in complete.part.fragments


async def test_each_current_review_component_requires_an_authority_proof() -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    selection: AuthorityDecisionReviewSelection = AuthorityDecisionReviewSelection.model_validate(
        review_selection().model_dump() | {"needs": []}
    )
    agent: ClarificationEvidenceAgent = ClarificationEvidenceAgent(
        StructuredOutputGenerator(
            ClarificationModel(selection.model_dump_json()),
            GenerationPolicy(1, 10, 0, 1, 0, 12000),
            LangChainTokenCounter(2, chat_prompt=False),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        )
    )
    with pytest.raises(StructuredGenerationFailure, match="schema_invalid"):
        await agent.review(
            question, context, ExecutionBudget(1, monotonic() + 10, 10, correction_retries=0)
        )


def test_compact_review_keeps_current_and_prior_answers_without_duplicate_current_history() -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    question.status = "answered"
    prior: ClarificationQuestion = ClarificationQuestion.model_validate(
        question.model_dump() | {"id": uuid4(), "gap_key": "earlier-choice"}
    )
    current: DecisionResult = DecisionResult(
        operation_id=uuid4(),
        run_id=uuid4(),
        question_id=question.id,
        question_revision=question.revision,
        decision_id=uuid4(),
        kind="answer",
        text="Keep the transition unconfirmed until acknowledgement.",
        basis="Owner decision",
        author_id=uuid4(),
        author="Architect",
        created_at=datetime(2026, 12, 13, tzinfo=UTC),
        requirement_ids=tuple(question.requirement_ids),
    )
    previous: DecisionResult = DecisionResult.model_validate(
        current.model_dump()
        | {
            "operation_id": uuid4(),
            "decision_id": uuid4(),
            "question_id": prior.id,
            "text": "The earlier source-bound answer remains available.",
        }
    )
    context = ClarificationContextBuilder().build_fragments(
        context.part.fragments,
        list(context.requirements),
        [question, prior],
        [current, previous],
        context.profile,
        pipeline_versions=current_extraction_pipeline_versions(),
    )
    agent: ClarificationEvidenceAgent = ClarificationEvidenceAgent(
        StructuredOutputGenerator(
            ClarificationModel(""),
            GenerationPolicy(1, 10, 0, 1, 0, 12000),
            LangChainTokenCounter(2, chat_prompt=False),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        )
    )
    payload: SourceReviewPayload = SourceReviewPayload.model_validate_json(
        agent.request(question, context).messages[-1].content
    )
    assert payload.question.text == question.text
    assert [item.id for item in payload.history] == [prior.id]
    assert {item.decision_id: item.text for item in payload.decisions} == {
        current.decision_id: current.text,
        previous.decision_id: previous.text,
    }
    assert set(payload.question.subject_fragment_ids) <= {
        item.fragment_id for item in payload.fragments
    }


@pytest.fixture(name="saved_A_reviews")
def saved_a_reviews_fixture() -> list[DecisionReviewSelection]:
    path: Path = (
        Path(__file__).parents[3]
        / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results/saved-A-decomposition-429c99b.json"
    )
    return [DecisionReviewSelection.model_validate(item) for item in json.loads(path.read_text())]


async def test_saved_A_unnecessary_components_stop_review_without_claiming_full_analysis_complete(
    saved_A_reviews: list[DecisionReviewSelection],
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    assert context.pipeline_versions is not None
    context = replace(
        context,
        pipeline_versions=context.pipeline_versions.model_copy(
            update={"clarification_review_prompt_version": "clarify-review-12"}
        ),
    )
    assert [len(item.decisions) for item in saved_A_reviews] == [2, 1, 1, 2, 2]
    first: DecisionReviewSelection = saved_A_reviews[0]
    for item in first.decisions:
        item.decision.subject_fragment_ids = ["f0"]
        item.evidence_fragment_ids = ["f0"]
    first.evidence_fragment_ids = ["f0"]
    model: ClarificationModel = ClarificationModel(first.model_dump_json())
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 60, 0, 20, 0, 12000),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    fragments: tuple[ContextFragment, ...] = tuple(
        replace(item, text=item.text + " additional source context" * 400) if index else item
        for index, item in enumerate(context.part.fragments)
    )
    context = replace(
        context,
        all_fragments=fragments,
        part=replace(context.part, fragments=fragments),
        profile=replace(context.profile, context_window=6500, output_limit=1000),
    )
    review: ClarificationReview = ClarificationReview(ClarificationAgent(generator))
    budget: ExecutionBudget = ExecutionBudget(1, monotonic() + 60, 20, correction_retries=0)
    windows: list[ClarificationContext] = await review.source_review_windows(
        context, question, budget
    )
    assert len(windows) > 1
    progress: ClarificationReviewProgress = ClarificationReviewProgress(context, 0, None)
    verdicts: list[DecisionReviewVerdict] = await review.decision_verdicts(
        context, question, budget, progress
    )
    assert not retain_necessary_decisions(verdicts)
    assert len(model.requests) == 1
    assert not progress.coverage.complete


class CanonicalReviewModel(ClarificationModel):
    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        self.payload = (
            review_selection().model_dump_json()
            if issubclass(schema, DecisionReviewSelection)
            else AuthorityDecisionReassessmentSelection(
                needs=need_proofs([0]),
                resolved=False,
                reason="The required external acknowledgement is still undecided.",
                evidence_fragment_ids=[],
                answer_decision_ids=[],
                assessments=[
                    DecisionEvidenceAssessment(
                        component_index=0,
                        in_scope=True,
                        premise_supported=True,
                        answer_present=False,
                        design_dependency="blocking",
                        reason="The transition needs a commitment policy.",
                        evidence_fragment_ids=["f0"],
                    )
                ],
            ).model_dump_json()
        )
        return await super().invoke(request, schema)


async def test_unresolved_external_commitment_is_checked_against_the_full_source_and_stays_blocking() -> (
    None
):
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    fragments: tuple[ContextFragment, ...] = tuple(
        replace(item, text=item.text + " additional source context" * 400) if index else item
        for index, item in enumerate(context.part.fragments)
    )
    context = replace(
        context,
        all_fragments=fragments,
        part=replace(context.part, fragments=fragments),
        profile=replace(context.profile, context_window=6500, output_limit=1000),
    )
    model: CanonicalReviewModel = CanonicalReviewModel("")
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 60, 0, 20, 0, 12000),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    review: ClarificationReview = ClarificationReview(ClarificationAgent(generator))
    budget: ExecutionBudget = ExecutionBudget(20, monotonic() + 60, 20, correction_retries=0)
    progress: ClarificationReviewProgress = ClarificationReviewProgress(context, 0, None)
    verdicts: list[DecisionReviewVerdict] = await review.decision_verdicts(
        context, question, budget, progress
    )
    kept: list[ClarificationQuestion] = retain_necessary_decisions(verdicts)
    assert len(kept) == 1
    assert kept[0].blocking
    assert len(model.requests) > 2
    payloads: list[SourceReviewPayload] = [
        SourceReviewPayload.model_validate_json(request.messages[-1].content)
        for request in model.requests[1:]
    ]
    assert all(
        len(payload.components) == 1 and payload.components[0].text == kept[0].text
        for payload in payloads
    )
    assert any(
        fragments[-1].text[-200:] in fragment.text
        for payload in payloads
        for fragment in payload.fragments
    )
    assert not progress.coverage.complete


@pytest.mark.parametrize("indices", [[0], [], [1], [0, 0]])
async def test_reassessment_preserves_the_frozen_decision_and_rejects_missing_or_replaced_components(
    indices: list[int],
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    original: DecisionReviewVerdict = bind_decision_review(review_selection(), context, question)
    context = replace(context, review_components=tuple(original.decisions))
    response: DecisionReassessmentSelection = AuthorityDecisionReassessmentSelection(
        needs=need_proofs(indices),
        resolved=False,
        reason="The same commitment policy remains necessary.",
        evidence_fragment_ids=[],
        answer_decision_ids=[],
        assessments=[
            DecisionEvidenceAssessment(
                component_index=index,
                in_scope=True,
                premise_supported=True,
                answer_present=False,
                design_dependency="nonblocking",
                reason="Commit can wait for the owner's decision.",
                evidence_fragment_ids=["f0"],
            )
            for index in indices
        ],
    )
    model: ClarificationModel = ClarificationModel(response.model_dump_json())
    agent: ClarificationEvidenceAgent = ClarificationEvidenceAgent(
        StructuredOutputGenerator(
            model,
            GenerationPolicy(1, 10, 0, 1, 0, 12000),
            LangChainTokenCounter(2, chat_prompt=False),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        )
    )
    before: str = original.model_dump_json()
    budget: ExecutionBudget = ExecutionBudget(1, monotonic() + 10, 10, correction_retries=0)
    if indices == [0]:
        result: SourceReviewVerdict = await agent.review(question, context, budget)
        assert isinstance(result, DecisionReviewVerdict)
        assert result.decisions[0].question == original.decisions[0].question
        assert not retain_necessary_decisions([original, result])[0].blocking
    else:
        with pytest.raises(StructuredGenerationFailure, match="schema_invalid"):
            await agent.review(question, context, budget)
    assert original.model_dump_json() == before


@pytest.mark.parametrize("change_version", [False, True])
def test_answer_survives_regrouping_only_for_the_same_immutable_source_version(
    change_version: bool,
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    question.status = "answered"
    regrouped: RequirementView = RequirementView(
        id=uuid4(),
        category=context.requirements[0].category,
        original_text="\n".join(item.original_text for item in context.requirements),
        normalized_text="\n".join(item.original_text for item in context.requirements),
        sources=[source for requirement in context.requirements for source in requirement.sources],
    )
    fragments = (
        tuple(replace(item, version_id=uuid4()) for item in context.part.fragments)
        if change_version
        else context.part.fragments
    )
    matcher: ClarificationHistoryMatcher = ClarificationHistoryMatcher(fragments, (regrouped,))
    rebound: ClarificationQuestion | None = matcher.rebind(question)
    if change_version:
        assert rebound is None
    else:
        assert rebound is not None
        assert rebound.requirement_ids == [regrouped.id]
        assert rebound.status == "answered"
        assert rebound.id == question.id
        assert rebound.sources == question.sources


@pytest.mark.parametrize(
    ("indices", "answered"), [([0], True), ([0], False), ([], True), ([1], True), ([0, 0], True)]
)
def test_resolved_frozen_review_keeps_every_original_component_with_its_actual_answer(
    indices: list[int], answered: bool
) -> None:
    context: ClarificationContext
    question: ClarificationQuestion
    context, question = review_context()
    original: DecisionReviewVerdict = bind_decision_review(review_selection(), context, question)
    context = replace(context, review_components=tuple(original.decisions))
    response: AuthorityDecisionReassessmentSelection = AuthorityDecisionReassessmentSelection(
        resolved=True,
        reason="The supplied source answers the complete fixed choice.",
        evidence_fragment_ids=["f0"],
        answer_decision_ids=[],
        needs=need_proofs(indices),
        assessments=[
            DecisionEvidenceAssessment(
                component_index=index,
                in_scope=True,
                premise_supported=True,
                answer_present=answered,
                design_dependency="none",
                reason="The exact required choice is already specified.",
                evidence_fragment_ids=["f0"],
            )
            for index in indices
        ],
    )
    if indices != [0] or not answered:
        with pytest.raises(ValueError, match=r"frozen decision|frozen component"):
            bind_decision_reassessment(response, context, question)
        return
    result: DecisionReviewVerdict = bind_decision_reassessment(response, context, question)
    assert result.resolved
    assert result.decisions[0].question == original.decisions[0].question
    assert result.decisions[0].answer_present
    assert context.pipeline_versions is not None
    historical: ClarificationContext = replace(
        context,
        pipeline_versions=context.pipeline_versions.model_copy(
            update={"clarification_review_prompt_version": "clarify-review-14"}
        ),
    )
    with pytest.raises(ValueError, match="resolved reassessment"):
        bind_decision_reassessment(response, historical, question)
