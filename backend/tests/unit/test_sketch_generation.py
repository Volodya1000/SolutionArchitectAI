from dataclasses import replace
from uuid import uuid5

import pytest
from pydantic import ValidationError

from backend.test_helpers.sketch_generation import (
    NAMESPACE,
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
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.sketch_context import sketch_sources
from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.internal.validation.sketch_validation import validated_sketch
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEdgeKind,
    SketchGraph,
    SketchKind,
    SketchNode,
    SketchNodeKind,
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    GeneratedSketch,
    SketchGenerationContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.infrastructure.rendering.sketch_diagram_generator import (
    SketchDiagramGenerator,
)


class CapturingRenderer:
    def __init__(self) -> None:
        self.requests: list[str] = []

    async def render(self, puml: str) -> bytes:
        self.requests.append(puml)
        return (
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>bad()</script><text>safe</text></svg>'
        )


@pytest.mark.anyio
async def test_arbitrary_brd_generates_pinned_graph_through_real_structured_workflow() -> None:
    model: ScriptedModel = ScriptedModel([response_fixture().model_dump_json()])
    context: SketchGenerationContext = context_fixture()
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context,
        SketchKind.DATA_FLOW,
        "Покажи поток остатков",
    )
    assert [(node.id, node.label) for node in result.nodes] == [("north", "Север"), ("south", "Юг")]
    assert [node.kind for node in result.nodes] == [SketchNodeKind.SYSTEM, SketchNodeKind.SYSTEM]
    assert [(edge.source, edge.target, edge.protocol) for edge in result.edges] == [
        ("north", "south", "HTTPS")
    ]
    assert result.sources[0].pin is not None
    assert result.sources[0].pin.document_id == uuid5(NAMESPACE, "document")
    assert result.sources[0].pin.version_id == uuid5(NAMESPACE, "version")
    assert result.sources[0].pin.sha256 == "b" * 64
    assert result.sources[0].pin.quote == SOURCE_TEXT
    assert context.model == ArchitectureModel(workspace_id=NAMESPACE, name="Склад")
    assert len(model.requests) == 1
    assert SOURCE_TEXT in model.requests[0].messages[1].content


@pytest.mark.anyio
async def test_invalid_citation_is_corrected_within_bounded_requests() -> None:
    valid: str = response_fixture().model_dump_json()
    model: ScriptedModel = ScriptedModel([valid.replace(SOURCE_TEXT, "Invented quote"), valid])
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context_fixture(),
        SketchKind.DATA_FLOW,
        "Покажи данные",
    )
    assert result.edges[0].evidence[0].quote == SOURCE_TEXT
    assert len(model.requests) == 2


@pytest.mark.anyio
@pytest.mark.parametrize(("window", "text"), [(2300, SOURCE_TEXT), (50000, "x" * 20001)])
async def test_oversized_input_is_rejected_before_provider_call(window: int, text: str) -> None:
    model: ScriptedModel = ScriptedModel([])
    raised: pytest.ExceptionInfo[StructuredGenerationFailure]
    with pytest.raises(StructuredGenerationFailure) as raised:
        await agent_fixture(model, window).generate_sketch(
            context_fixture(text), SketchKind.DATA_FLOW, "Покажи данные"
        )
    assert raised.value.reason == StructuredErrorCode.CONTEXT_TOO_LARGE
    assert not model.requests


def test_complete_small_document_can_have_more_than_160_fragments() -> None:
    context: SketchGenerationContext = context_fixture()
    fragment: ContextFragment = context.source_fragments[0]
    fragments: tuple[ContextFragment, ...] = tuple(
        replace(fragment, fragment_id=uuid5(NAMESPACE, f"fragment-{index}"), text=f"Строка {index}")
        for index in range(189)
    )
    sources: tuple[SketchSource, ...] = sketch_sources(replace(context, source_fragments=fragments))
    assert len(sources) == 189
    assert sources[-1].text == "Строка 188"


@pytest.mark.anyio
async def test_revision_preserves_prior_immutable_graph_and_sends_change_as_data() -> None:
    context: SketchGenerationContext = context_fixture()
    response: SketchResponse = response_fixture()
    prior: SketchGraph = SketchGraph(**response.model_dump(), sources=sketch_sources(context))
    before: str = prior.model_dump_json()
    revised: SketchResponse = SketchResponse(
        **{**response.model_dump(), "title": "Уточнённый поток"}
    )
    model: ScriptedModel = ScriptedModel([revised.model_dump_json()])
    instruction: str = "Измени заголовок; !include http://example.invalid/secret"
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context, prior.kind, instruction, prior
    )
    assert result.title == "Уточнённый поток"
    assert result.nodes == prior.nodes
    assert prior.model_dump_json() == before
    assert instruction in model.requests[0].messages[1].content
    assert instruction not in model.requests[0].messages[0].content
    assert '"previous_graph"' in model.requests[0].messages[1].content


def test_valid_data_flow_cannot_replace_a_requested_intersystem_call_diagram() -> None:
    context: SketchGenerationContext = context_fixture()
    raised: pytest.ExceptionInfo[EvidenceValidationFailure]
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(
            response_fixture(), context, SketchKind.INTERSYSTEM, sketch_sources(context), None
        )
    assert raised.value.field_path == "kind"
    assert raised.value.reason == "different_requested_sketch_kind"


@pytest.mark.parametrize(
    ("kind", "source", "target"),
    [(SketchEdgeKind.READ, "north", "south"), (SketchEdgeKind.WRITE, "north", "south")],
)
def test_storage_access_rejects_non_data_endpoints(
    kind: SketchEdgeKind, source: str, target: str
) -> None:
    response: SketchResponse = response_fixture()
    edge: SketchEdge = SketchEdge(
        **{**response.edges[0].model_dump(), "kind": kind, "source": source, "target": target}
    )
    with pytest.raises(ValidationError, match="direction"):
        SketchGraph(
            **{**response.model_dump(), "edges": (edge,)}, sources=sketch_sources(context_fixture())
        )


@pytest.mark.anyio
async def test_rendering_uses_projector_and_existing_svg_sanitizer() -> None:
    response: SketchResponse = response_fixture()
    graph: SketchGraph = SketchGraph(
        **response.model_dump(), sources=sketch_sources(context_fixture())
    )
    renderer: CapturingRenderer = CapturingRenderer()
    result: GeneratedSketch = await SketchDiagramGenerator(renderer).render(graph)
    assert renderer.requests == [result.puml]
    assert b"script" not in result.svg
    assert b"safe" in result.svg


def test_fragment_pin_preserves_verified_document_metadata() -> None:
    context: SketchGenerationContext = context_fixture()
    fragment: ContextFragment = context.source_fragments[0]
    original: SourcePin = SourcePin(
        id=uuid5(NAMESPACE, "original-pin"),
        document_id=fragment.file_id,
        version_id=fragment.version_id,
        sha256=fragment.sha256,
        original_name="warehouse.pdf",
        media_type="application/pdf",
        size_bytes=1234,
        parser_version="documents-v1",
        parse_digest="c" * 64,
    )
    sources: tuple[SketchSource, ...] = sketch_sources(
        replace(context, model=replace(context.model, sources=(original,)))
    )
    pin: SourcePin | None = sources[0].pin
    assert pin is not None
    assert (
        pin.original_name,
        pin.media_type,
        pin.size_bytes,
        pin.parser_version,
        pin.parse_digest,
    ) == (
        "warehouse.pdf",
        "application/pdf",
        1234,
        "documents-v1",
        "c" * 64,
    )
    assert (pin.fragment_id, pin.locator, pin.quote) == (
        fragment.fragment_id,
        fragment.locator,
        SOURCE_TEXT,
    )
    assert pin.id != original.id


@pytest.mark.anyio
@pytest.mark.parametrize(
    "change", ["unknown_object", "changed_node_id", "changed_edge_id", "wrong_kind"]
)
async def test_unresolved_identity_or_changed_stable_key_cannot_be_returned(change: str) -> None:
    context: SketchGenerationContext = context_fixture()
    response: SketchResponse = response_fixture()
    previous: SketchGraph = SketchGraph(**response.model_dump(), sources=sketch_sources(context))
    node: SketchNode = response.nodes[0]
    edge: SketchEdge = response.edges[0]
    kind: SketchKind = response.kind
    if change == "unknown_object":
        node = SketchNode(**{**node.model_dump(), "existing_object_id": NAMESPACE})
    elif change == "changed_node_id":
        node = SketchNode(**{**node.model_dump(), "id": "new_source"})
        edge = SketchEdge(**{**edge.model_dump(), "source": "new_source"})
    elif change == "changed_edge_id":
        edge = SketchEdge(**{**edge.model_dump(), "id": "new_flow"})
    else:
        kind = SketchKind.INTERSYSTEM
    invalid: SketchResponse = SketchResponse(
        **{
            **response.model_dump(),
            "kind": kind,
            "nodes": (node, response.nodes[1]),
            "edges": (edge,),
        }
    )
    model: ScriptedModel = ScriptedModel([invalid.model_dump_json(), invalid.model_dump_json()])
    with pytest.raises(StructuredGenerationFailure):
        await agent_fixture(model).generate_sketch(context, response.kind, "Уточни эскиз", previous)
    assert len(model.requests) == 2
    assert previous.nodes[0].id == "north"
