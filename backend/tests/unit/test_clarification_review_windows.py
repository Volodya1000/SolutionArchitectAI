import json
from dataclasses import replace
from time import monotonic
from typing import Final
from uuid import uuid4

import pytest
from pydantic import BaseModel

from backend.test_helpers.clarification_models import referenced_requirement
from backend.test_helpers.document_builders import document
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
    ClarificationPayload,
)
from solution_architect_ai.application.internal.models.clarification_review_input import (
    SourceReviewPayload,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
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


class ReviewWindowModel:
    def __init__(self) -> None:
        self.reviewed: list[tuple[str, ...]] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        if schema.__name__ == "ClarificationSet":
            context: ClarificationPayload = ClarificationPayload.model_validate_json(
                request.messages[1].content
            )
            value: dict[str, object] = {
                "questions": [
                    {
                        "gap_key": "authorization:owner",
                        "text": "Who authorizes a request?",
                        "basis": "The authorized owner is missing",
                        "dependent_decision": "Trust boundary",
                        "blocking": True,
                        "requirement_ids": [context.requirements[0].id],
                        "evidence": [
                            {
                                "fragment_id": context.fragments[0].fragment_id,
                                "quote": context.fragments[0].text,
                            }
                        ],
                    }
                ]
                if context.requirements
                else []
            }
        else:
            context_review: SourceReviewPayload = SourceReviewPayload.model_validate_json(
                request.messages[1].content
            )
            self.reviewed.append(tuple(item.text for item in context_review.fragments))
            value = {
                "resolved": False,
                "reason": "No owner is defined",
                "evidence_fragment_ids": [],
                "relevance": "business_decision",
                "blocking_justified": True,
            }
        return StructuredResponse(json.dumps(value), "stop")


async def test_source_cross_check_packs_sources_without_repeating_candidate_registry() -> None:
    source: ParsedDocument = document(
        uuid4(), "Requests require approval. The owner is unspecified."
    )
    source = replace(
        source,
        fragments=tuple(
            DocumentFragment(
                uuid4(),
                f"Request group {index} requires approval; owner unspecified.",
                SourceLocator(LocatorKind.LINES, index + 1, index + 1),
            )
            for index in range(3)
        ),
    )
    requirements: list[RequirementView] = [
        referenced_requirement(source, source.fragments[index % 3]) for index in range(4)
    ]
    for index, requirement in enumerate(requirements):
        requirement.original_text = f"Candidate {index}. " * 150
        requirement.normalized_text = f"Approval condition {index}. " * 100
    context: ClarificationContext = ClarificationContextBuilder().build(
        (source,), requirements, [], [], ModelProfile("test", StructuredMode.JSON_TEXT, 6000, 512)
    )
    model: ReviewWindowModel = ReviewWindowModel()
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 10, 0, 128, 0, 1000),
        LangChainTokenCounter(2, chat_prompt=False),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )

    result: ClarificationReviewResult = await ClarificationReview(
        ClarificationAgent(generator)
    ).run(context, ExecutionBudget(128, monotonic() + 10, 5, correction_retries=0))

    assert len(result.questions) == 1
    assert set(result.questions[0].requirement_ids) == {item.id for item in requirements}
    assert model.reviewed == [tuple(item.text for item in source.fragments)]
    assert result.coverage.complete
