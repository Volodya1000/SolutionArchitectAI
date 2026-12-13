import json
from time import monotonic
from typing import Final
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.clarification_models import ClarificationModel, referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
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
    QuestionReviewSelection,
    QuestionReviewVerdict,
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.clarification_step_models import (
    ClarificationStepResult,
    SourceReviewWindowResult,
    clarification_step_adapter,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


@pytest.mark.parametrize("relevance", ["implementation_detail", "business_decision"])
async def test_review_distinguishes_design_choice_from_nonblocking_business_decision(
    relevance: str,
) -> None:
    source: ParsedDocument = document(uuid4(), "A conflict is shown to the employee.")
    requirement: RequirementView = referenced_requirement(source, source.fragments[0])
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,),
        [requirement],
        [],
        [],
        ModelProfile("test", StructuredMode.JSON_TEXT, 16000, 2048),
    )
    question: ClarificationQuestion = ClarificationQuestion(
        id=uuid4(),
        gap_key="conflict:display",
        text="Which display interaction should be used?",
        basis="The display mechanism is unspecified",
        dependent_decision="Client interaction",
        blocking=True,
        requirement_ids=[requirement.id],
        sources=requirement.sources,
    )
    model: ClarificationModel = ClarificationModel(
        json.dumps(
            {
                "resolved": False,
                "reason": "The required visible outcome is already defined",
                "evidence_fragment_ids": ["f0"],
                "relevance": relevance,
                "blocking_justified": False,
            }
        )
    )
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 10, 0, 1, 0, 12000),
        LangChainTokenCounter(2, chat_prompt=False),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )

    omitted: bool = await ClarificationReview(ClarificationAgent(generator)).has_resolving_evidence(
        question, [context], ExecutionBudget(1, monotonic() + 10, 5, correction_retries=0)
    )

    assert omitted is (relevance == "implementation_detail")
    if not omitted:
        assert not question.blocking
    assert question.requirement_ids == [requirement.id]
    assert question.sources == requirement.sources


def test_question_disposition_round_trips_through_the_saved_review_step() -> None:
    verdict: QuestionReviewVerdict = QuestionReviewVerdict(
        resolved=False,
        reason="Source already defines the visible conflict",
        evidence=[Evidence(fragment_id="f0", quote="A conflict is shown")],
        relevance="implementation_detail",
        blocking_justified=False,
    )
    saved: SourceReviewWindowResult = SourceReviewWindowResult(verdict=verdict, model_requests=1)
    restored: ClarificationStepResult = clarification_step_adapter().validate_json(
        saved.model_dump_json()
    )
    assert restored == saved
    assert isinstance(restored, SourceReviewWindowResult)
    assert isinstance(restored.verdict, QuestionReviewVerdict)
    assert restored.verdict.relevance == "implementation_detail"
    assert restored.verdict.blocking_justified is False


def test_review_cannot_omit_or_unblock_a_question_without_grounds() -> None:
    with pytest.raises(ValidationError, match="requires verified grounds"):
        QuestionReviewVerdict(
            resolved=False,
            reason="A model opinion is not evidence",
            relevance="implementation_detail",
            blocking_justified=False,
        )


def test_current_review_requires_classification_while_legacy_wire_stays_valid() -> None:
    legacy_payload: str = '{"resolved":false,"reason":"Missing business decision"}'
    assert not SourceReviewVerdict.model_validate_json(legacy_payload).resolved
    with pytest.raises(ValidationError, match="relevance"):
        QuestionReviewVerdict.model_validate_json(legacy_payload)
    with pytest.raises(ValidationError, match="relevance"):
        QuestionReviewSelection.model_validate_json(legacy_payload)
