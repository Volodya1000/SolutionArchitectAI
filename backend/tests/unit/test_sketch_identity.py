from dataclasses import replace
from typing import Final
from uuid import UUID

import pytest
from pydantic import BaseModel

from backend.test_helpers.sketches import sketch_graph, sketch_model
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.sketch_generation_agent import (
    SketchGenerationAgent,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.sketch_agent_models import (
    ColdStartSketchResponse,
    SketchResponse,
)
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.policies.sketch_policy import SketchGenerationPolicy
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEvidence,
    SketchGraph,
    SketchKind,
    SketchNode,
)
from solution_architect_ai.application.models.outbound.sketch_models import SketchGenerationContext
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

WORKSPACE: Final[UUID] = UUID(int=4)


class IdentityModel:
    def __init__(self, text: str) -> None:
        self.text: str = text
        self.schemas: list[type[BaseModel]] = []

    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        self.schemas.append(schema)
        return StructuredResponse(text=self.text, finish_reason="stop")


class CharacterCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(message.content) for message in messages)


def identity_agent(model: IdentityModel) -> SketchGenerationAgent:
    return SketchGenerationAgent(
        StructuredOutputGenerator(
            model,
            GenerationPolicy(1, 10, 0, 1, 0, 48000),
            CharacterCounter(),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        ),
        ModelProfile("test", StructuredMode.JSON_TEXT, 50000, 2000),
        SketchGenerationPolicy(1, 10, 5, 0, 0),
    )


def identity_context_response(empty: bool) -> tuple[SketchGenerationContext, SketchResponse]:
    model: ArchitectureModel = sketch_model(WORKSPACE)
    model = replace(model, objects=() if empty else model.objects[:1])
    response: SketchResponse = SketchResponse(
        **sketch_graph(SketchKind.DATA_FLOW).model_dump(exclude={"sources"})
    )
    source: SketchNode = SketchNode(
        **{
            **response.nodes[0].model_dump(),
            "existing_object_id": None if empty else UUID(int=11),
            "evidence": response.nodes[0].evidence
            if empty
            else (SketchEvidence(ref="S2", quote="Source A"),),
        }
    )
    target: SketchNode = SketchNode(
        **{**response.nodes[1].model_dump(), "existing_object_id": None}
    )
    response = SketchResponse(**{**response.model_dump(), "nodes": (source, target)})
    context: SketchGenerationContext = SketchGenerationContext(
        task_id=UUID(int=9),
        source=DraftDiagramSource(version=1, digest="b" * 64),
        revision_label="Draft",
        model_digest="b" * 64,
        model=model,
        source_fragments=(
            ContextFragment(
                file_id=UUID(int=20),
                version_id=UUID(int=21),
                sha256="a" * 64,
                fragment_id=UUID(int=22),
                locator=SourceLocator(LocatorKind.LINES, 1, 1),
                text="Source A sends records to Target B",
                offset=0,
            ),
        ),
    )
    return context, response


@pytest.mark.anyio
async def test_cold_start_selects_null_only_schema_and_accepts_omitted_existing_ids() -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = identity_context_response(empty=True)
    text: str = response.model_dump_json(exclude={"nodes": {"__all__": {"existing_object_id"}}})
    decoded: SketchResponse = ColdStartSketchResponse.model_validate_json(text)
    assert isinstance(decoded, SketchResponse)
    model: IdentityModel = IdentityModel(text)
    result: SketchGraph = await identity_agent(model).generate_sketch(
        context, response.kind, "Show flows"
    )
    assert model.schemas == [ColdStartSketchResponse]
    assert all(node.existing_object_id is None for node in result.nodes)
    assert result.nodes == response.nodes


@pytest.mark.anyio
async def test_cold_start_rejects_invented_uuid_instead_of_discarding_it() -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = identity_context_response(empty=True)
    node: SketchNode = SketchNode(
        **{**response.nodes[0].model_dump(), "existing_object_id": UUID(int=999)}
    )
    invalid: SketchResponse = SketchResponse(
        **{**response.model_dump(), "nodes": (node, response.nodes[1])}
    )
    before: str = invalid.model_dump_json()
    model: IdentityModel = IdentityModel(before)
    with pytest.raises(StructuredGenerationFailure) as raised:
        await identity_agent(model).generate_sketch(context, response.kind, "Show flows")
    assert raised.value.reason == StructuredErrorCode.SCHEMA_INVALID
    assert raised.value.diagnostic == "nodes.0.existing_object_id: none_required"
    assert model.schemas == [ColdStartSketchResponse]
    assert invalid.model_dump_json() == before


@pytest.mark.anyio
async def test_nonempty_catalog_keeps_reuse_schema_and_validates_evidence() -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = identity_context_response(empty=False)
    model: IdentityModel = IdentityModel(response.model_dump_json())
    result: SketchGraph = await identity_agent(model).generate_sketch(
        context, response.kind, "Reuse catalog"
    )
    assert model.schemas == [SketchResponse]
    assert result.nodes[0].existing_object_id == UUID(int=11)
    assert result.nodes[0].evidence == (SketchEvidence(ref="S2", quote="Source A"),)


@pytest.mark.anyio
@pytest.mark.parametrize("defect", ["unknown_id", "missing_object_evidence"])
async def test_nonempty_catalog_still_rejects_invalid_reuse(defect: str) -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = identity_context_response(empty=False)
    node: SketchNode = response.nodes[0]
    if defect == "unknown_id":
        node = SketchNode(**{**node.model_dump(), "existing_object_id": UUID(int=999)})
    else:
        node = SketchNode(**{**node.model_dump(), "evidence": response.edges[0].evidence})
    invalid: SketchResponse = SketchResponse(
        **{**response.model_dump(), "nodes": (node, response.nodes[1])}
    )
    model: IdentityModel = IdentityModel(invalid.model_dump_json())
    with pytest.raises(StructuredGenerationFailure) as raised:
        await identity_agent(model).generate_sketch(context, response.kind, "Reuse catalog")
    assert raised.value.reason == StructuredErrorCode.EVIDENCE_INVALID
    assert model.schemas == [SketchResponse]
