"""Captured proxy statements cannot become unconditional obligations again."""

import json
from pathlib import Path
from time import monotonic
from typing import Final
from uuid import uuid4

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.clarification_models import ClarificationModel
from solution_architect_ai.application.internal.agents.requirements_extraction_agent import (
    RequirementsExtractionAgent,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.models.extraction_agent_models import (
    AgentRequest,
    AgentResult,
)
from solution_architect_ai.application.internal.models.extraction_output import ExtractedRequirement
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

RESULTS: Final[Path] = Path(__file__).parents[3] / "docs/technical/evidence/pilot-P04/results"
pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


@pytest.mark.parametrize("label", ["final", "repeat"])
async def test_selected_proxy_clause_preserves_its_scope_and_protocols(label: str) -> None:
    saved: dict[str, object] = json.loads((RESULTS / f"{label}-A.json").read_text())
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(saved["parsed"])
    fragments: tuple[ContextFragment, ...] = tuple(
        ContextFragment(
            document.file_id,
            document.version_id,
            document.sha256,
            item.fragment_id,
            item.locator,
            item.text,
            0,
            len(item.text),
        )
        for item in document.fragments
        if item.locator.path in {f"page/3/line/{line}" for line in range(52, 57)}
    )
    payload: str = json.dumps(
        {
            "requirements": [
                {"category": "constraint", "source_fragment_ids": ["f0", "f1", "f2", "f3", "f4"]}
            ],
            "contradictions": [],
            "non_requirement_fragments": [],
        }
    )
    agent: RequirementsExtractionAgent = RequirementsExtractionAgent(
        StructuredOutputGenerator(
            ClarificationModel(payload),
            GenerationPolicy(1, 10, 0, 1, 0, 12000),
            LangChainTokenCounter(2, chat_prompt=False),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        )
    )
    result: AgentResult = await agent.extract(
        AgentRequest(
            uuid4(),
            uuid4(),
            uuid4(),
            uuid4(),
            ContextPart("proxy", fragments, (), 0, extraction_contract_version="requirements-5"),
            ModelProfile("test", StructuredMode.JSON_TEXT, 32768, 6912),
        ),
        ExecutionBudget(1, monotonic() + 10, 10, correction_retries=0),
    )
    assert len(result.payload.requirements) == 1
    requirement: ExtractedRequirement = result.payload.requirements[0]
    assert (
        requirement.normalized_text
        == requirement.original_text
        == "\n".join(item.text for item in fragments)
    )
    assert [(item.fragment_id, item.quote) for item in requirement.evidence] == [
        (str(item.fragment_id), item.text) for item in fragments
    ]
    assert not result.payload.gaps
