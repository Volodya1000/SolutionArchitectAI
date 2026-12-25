import asyncio
from pathlib import Path

import pytest
from pydantic import BaseModel

from backend.test_helpers.sketch_generation import (
    SOURCE_TEXT,
    ScriptedModel,
    agent_fixture,
    context_fixture,
    response_fixture,
)
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.sketch_generation_agent import (
    SketchGenerationAgent,
)
from solution_architect_ai.application.internal.policies.sketch_policy import SketchGenerationPolicy
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchGraph,
    SketchKind,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.config.models import LLMSettings, RetryConfig
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.sketches import SketchProvider


class WaitingModel(ScriptedModel):
    async def invoke[T: BaseModel](
        self, request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        self.requests.append(request)
        await asyncio.Event().wait()
        raise AssertionError("The model operation should be cancelled by its timeout")


class SlowInvalidModel(ScriptedModel):
    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        await asyncio.sleep(0.15)
        return await super().invoke(request, schema)


@pytest.mark.anyio
async def test_di_allows_validation_retries_when_network_retries_are_zero(tmp_path: Path) -> None:
    valid: str = response_fixture().model_dump_json()
    invalid: str = valid.replace(SOURCE_TEXT, "Invented quotation")
    model: ScriptedModel = ScriptedModel([invalid, invalid, valid])
    template: SketchGenerationAgent = agent_fixture(model)
    settings: Settings = Settings(
        config_root=tmp_path,
        mode="test",
        llm=LLMSettings(
            context_window=50000,
            output_limit=2000,
            retry=RetryConfig(
                network_retries=0,
                validation_retries=2,
                max_total_requests=3,
                deadline_seconds=10,
                request_timeout_seconds=1,
            ),
        ),
    )
    result: SketchGraph = (
        await SketchProvider()
        .sketch_agent(template.structured_output_generator, settings)
        .generate_sketch(context_fixture(), SketchKind.DATA_FLOW, "Покажи данные")
    )
    assert result.edges[0].evidence[0].quote == SOURCE_TEXT
    assert len(model.requests) == 3


@pytest.mark.anyio
async def test_disabled_validation_retries_stop_after_one_invalid_response() -> None:
    invalid: str = response_fixture().model_dump_json().replace(SOURCE_TEXT, "Invented quotation")
    model: ScriptedModel = ScriptedModel([invalid])
    limits: SketchGenerationPolicy = SketchGenerationPolicy(3, 10, 1, 2, 0)
    raised: pytest.ExceptionInfo[StructuredGenerationFailure]
    with pytest.raises(StructuredGenerationFailure) as raised:
        await agent_fixture(model, limits=limits).generate_sketch(
            context_fixture(), SketchKind.DATA_FLOW, "Покажи данные"
        )
    assert raised.value.reason == StructuredErrorCode.EVIDENCE_INVALID
    assert len(model.requests) == 1


@pytest.mark.anyio
async def test_validation_retries_cannot_retry_network_failure() -> None:
    model: ScriptedModel = ScriptedModel(
        [
            StructuredGenerationFailure(StructuredErrorCode.CONNECTION, retryable=True),
        ]
    )
    limits: SketchGenerationPolicy = SketchGenerationPolicy(3, 10, 1, 0, 2)
    raised: pytest.ExceptionInfo[StructuredGenerationFailure]
    with pytest.raises(StructuredGenerationFailure) as raised:
        await agent_fixture(model, limits=limits).generate_sketch(
            context_fixture(), SketchKind.DATA_FLOW, "Покажи данные"
        )
    assert raised.value.reason == StructuredErrorCode.CONNECTION
    assert len(model.requests) == 1


@pytest.mark.anyio
async def test_request_timeout_is_independent_of_total_deadline() -> None:
    model: WaitingModel = WaitingModel([])
    limits: SketchGenerationPolicy = SketchGenerationPolicy(3, 0.2, 0.02, 0, 2)
    raised: pytest.ExceptionInfo[StructuredGenerationFailure]
    with pytest.raises(StructuredGenerationFailure) as raised:
        await agent_fixture(model, limits=limits).generate_sketch(
            context_fixture(), SketchKind.DATA_FLOW, "Покажи данные"
        )
    assert raised.value.reason == StructuredErrorCode.TIMEOUT
    assert len(model.requests) == 1


@pytest.mark.anyio
async def test_total_deadline_covers_the_whole_validation_retry_sequence() -> None:
    invalid: str = response_fixture().model_dump_json().replace(SOURCE_TEXT, "Invented quotation")
    model: SlowInvalidModel = SlowInvalidModel([invalid, invalid, invalid])
    limits: SketchGenerationPolicy = SketchGenerationPolicy(3, 0.25, 0.2, 0, 2)
    raised: pytest.ExceptionInfo[StructuredGenerationFailure]
    with pytest.raises(StructuredGenerationFailure) as raised:
        await agent_fixture(model, limits=limits).generate_sketch(
            context_fixture(), SketchKind.DATA_FLOW, "Покажи данные"
        )
    assert raised.value.reason == StructuredErrorCode.DEADLINE_EXCEEDED
