from dataclasses import replace
from time import monotonic
from typing import Final
from uuid import uuid4

import pytest

from backend.test_helpers.clarification_models import ClarificationModel, referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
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
from solution_architect_ai.application.internal.models.decision_review_selection import (
    DecisionAssessmentSelection,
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
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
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


def review_selection() -> DecisionReviewSelection:
    return DecisionReviewSelection(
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
