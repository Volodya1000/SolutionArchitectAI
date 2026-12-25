import asyncio
import json
from collections import deque
from dataclasses import replace
from pathlib import Path
from typing import Final, Literal
from uuid import UUID, uuid5

import pytest
from pydantic import BaseModel, ValidationError

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.sketch_generation_agent import (
    SketchGenerationAgent,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.sketch_context import sketch_sources
from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.policies.sketch_policy import SketchGenerationPolicy
from solution_architect_ai.application.internal.prompts.sketch_prompt import sketch_messages
from solution_architect_ai.application.internal.validation.sketch_validation import validated_sketch
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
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
    SketchEdge,
    SketchEdgeKind,
    SketchEvidence,
    SketchGraph,
    SketchKind,
    SketchNode,
    SketchNodeKind,
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    DocumentSketchSource,
    GeneratedSketch,
    SketchGenerationContext,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.config.models import LLMSettings, RetryConfig
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.sketches import SketchProvider
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.rendering.sketch_diagram_generator import (
    SketchDiagramGenerator,
    project_sketch,
)
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

NAMESPACE: Final[UUID] = UUID("4703f2dd-0e5a-44c6-b55f-ccac39756204")
SOURCE_TEXT: Final[str] = "Система Север передаёт складские остатки системе Юг каждый час по HTTPS."


class CharacterCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(message.content) for message in messages)


class ScriptedModel:
    def __init__(self, responses: list[str | StructuredGenerationFailure]) -> None:
        self.responses: deque[str | StructuredGenerationFailure] = deque(responses)
        self.requests: list[StructuredRequest] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        self.requests.append(request)
        response: str | StructuredGenerationFailure = self.responses.popleft()
        if isinstance(response, StructuredGenerationFailure):
            raise response
        return StructuredResponse(text=response, finish_reason="stop")


class CapturingRenderer:
    def __init__(self) -> None:
        self.requests: list[str] = []

    async def render(self, puml: str) -> bytes:
        self.requests.append(puml)
        return (
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>bad()</script><text>safe</text></svg>'
        )


def context_fixture(text: str = SOURCE_TEXT) -> SketchGenerationContext:
    return SketchGenerationContext(
        task_id=NAMESPACE,
        source=DraftDiagramSource(version=1, digest="a" * 64),
        revision_label="Черновик 1",
        model_digest="a" * 64,
        model=ArchitectureModel(workspace_id=NAMESPACE, name="Склад"),
        source_fragments=(
            ContextFragment(
                file_id=uuid5(NAMESPACE, "document"),
                version_id=uuid5(NAMESPACE, "version"),
                sha256="b" * 64,
                fragment_id=uuid5(NAMESPACE, "fragment"),
                locator=SourceLocator(LocatorKind.PAGE, 2, 2),
                text=text,
                offset=0,
            ),
        ),
    )


def response_fixture() -> SketchResponse:
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S1", quote=SOURCE_TEXT),)
    return SketchResponse(
        kind=SketchKind.DATA_FLOW,
        title="Передача складских остатков",
        nodes=(
            SketchNode(
                id="north",
                kind=SketchNodeKind.SYSTEM,
                label="Север",
                description="Источник остатков",
                evidence=evidence,
            ),
            SketchNode(
                id="south",
                kind=SketchNodeKind.SYSTEM,
                label="Юг",
                description="Получатель остатков",
                evidence=evidence,
            ),
        ),
        edges=(
            SketchEdge(
                id="stock_transfer",
                source="north",
                target="south",
                kind=SketchEdgeKind.FLOW,
                label="Складские остатки",
                data="Остатки",
                frequency="Каждый час",
                protocol="HTTPS",
                evidence=evidence,
            ),
        ),
        notes=(),
    )


def test_only_document_previews_omit_detached_nodes_without_inventing_connections() -> None:
    context: SketchGenerationContext = context_fixture()
    preview: SketchGenerationContext = replace(
        context, source=DocumentSketchSource(context.source_fragments[0].version_id)
    )
    original: SketchResponse = response_fixture()
    bystander: SketchNode = SketchNode(
        id="observer",
        kind=SketchNodeKind.ACTOR,
        label="Наблюдатель",
        description="Внешний наблюдатель",
        evidence=original.nodes[0].evidence,
    )
    response: SketchResponse = SketchResponse(
        **original.model_dump(exclude={"nodes"}), nodes=(*original.nodes, bystander)
    )
    sources: tuple[SketchSource, ...] = sketch_sources(preview)

    graph: SketchGraph = validated_sketch(response, preview, original.kind, sources, None)
    normal: SketchGraph = validated_sketch(response, context, original.kind, sources, None)

    assert graph.nodes == original.nodes
    assert graph.edges == original.edges
    assert graph.sources == sources
    assert normal.nodes == (*original.nodes, bystander)


def agent_fixture(
    model: ScriptedModel, window: int = 50000, limits: SketchGenerationPolicy | None = None
) -> SketchGenerationAgent:
    policy: GenerationPolicy = GenerationPolicy(1, 10, 1, 2, 0, window, backoff_max=0, jitter=0)
    return SketchGenerationAgent(
        StructuredOutputGenerator(
            model,
            policy,
            CharacterCounter(),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        ),
        ModelProfile("fake", StructuredMode.JSON_TEXT, window, 2000),
        limits or SketchGenerationPolicy(2, 10, 5, 1, 2),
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
async def test_invalid_citation_is_corrected_within_bounded_requests(
    caplog: pytest.LogCaptureFixture,
) -> None:
    valid: str = response_fixture().model_dump_json()
    model: ScriptedModel = ScriptedModel([valid.replace(SOURCE_TEXT, "Invented quote"), valid])
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context_fixture(),
        SketchKind.DATA_FLOW,
        "Покажи данные",
    )
    assert result.edges[0].evidence[0].quote == SOURCE_TEXT
    assert len(model.requests) == 2
    assert "reason=evidence_invalid quote_not_in_referenced_source" in caplog.text
    assert "Invented quote" not in caplog.text
    assert SOURCE_TEXT not in caplog.text


@pytest.mark.anyio
@pytest.mark.parametrize(("window", "text"), [(2300, SOURCE_TEXT), (50000, "x" * 20001)])
async def test_oversized_input_is_rejected_before_provider_call(window: int, text: str) -> None:
    model: ScriptedModel = ScriptedModel([])
    with pytest.raises(StructuredGenerationFailure) as raised:
        await agent_fixture(model, window).generate_sketch(
            context_fixture(text), SketchKind.DATA_FLOW, "Покажи данные"
        )
    assert raised.value.reason == StructuredErrorCode.CONTEXT_TOO_LARGE
    assert not model.requests


@pytest.mark.parametrize("note", ["Уточнить данные (S42).", "Уточнить требование R-42."])
def test_sketch_rejects_unverified_prose_even_with_valid_edge_evidence(note: str) -> None:
    context: SketchGenerationContext = context_fixture()
    response: SketchResponse = response_fixture().model_copy(update={"notes": (note,)})
    with pytest.raises(EvidenceValidationFailure, match="prose"):
        validated_sketch(response, context, response.kind, sketch_sources(context), None)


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


def test_projector_escapes_code_and_preserves_human_labels_without_identity_noise() -> None:
    response: SketchResponse = response_fixture()
    label: str = 'Север "\n!include https://example.invalid <b>[[link]]'
    node: SketchNode = SketchNode(**{**response.nodes[0].model_dump(), "label": label})
    graph: SketchGraph = SketchGraph(
        **{**response.model_dump(), "nodes": (node, response.nodes[1])},
        sources=sketch_sources(context_fixture()),
    )
    puml: str = project_sketch(graph)
    assert puml == project_sketch(graph)
    assert "!include" not in puml
    assert "https://" not in puml
    assert "[[link]]" not in puml
    assert "<U+0022>" in puml
    assert "as n_6e6f727468" in puml
    assert '"north:' not in puml
    assert "a" * 64 not in puml
    assert "Складские остатки" in puml
    assert puml.count("@startuml") == puml.count("@enduml") == 1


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


def test_projection_safe_aliases_are_unique_for_hyphens_and_underscores() -> None:
    response: SketchResponse = response_fixture()
    first: SketchNode = SketchNode(**{**response.nodes[0].model_dump(), "id": "source-node"})
    second: SketchNode = SketchNode(**{**response.nodes[1].model_dump(), "id": "source_node"})
    edge: SketchEdge = SketchEdge(
        **{**response.edges[0].model_dump(), "source": first.id, "target": second.id}
    )
    graph: SketchGraph = SketchGraph(
        **{**response.model_dump(), "nodes": (first, second), "edges": (edge,)},
        sources=sketch_sources(context_fixture()),
    )
    puml: str = project_sketch(graph)
    assert "n_736f757263652d6e6f6465" in puml
    assert "n_736f757263655f6e6f6465" in puml
    assert "as n_source-node" not in puml


def test_revision_condition_is_visible_and_keeps_source_evidence() -> None:
    response: SketchResponse = response_fixture()
    source_text: str = SOURCE_TEXT + " Данные источника готовы к передаче."
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S1", quote=source_text),)
    source_edge: SketchEdge = SketchEdge(**{**response.edges[0].model_dump(), "evidence": evidence})
    response = SketchResponse(**{**response.model_dump(), "edges": (source_edge,)})
    sources: tuple[SketchSource, ...] = sketch_sources(context_fixture(source_text))
    original: SketchGraph = SketchGraph(**response.model_dump(), sources=sources)
    changed: SketchEdge = SketchEdge(
        **{
            **response.edges[0].model_dump(),
            "condition": "Данные источника готовы к передаче",
        }
    )
    revision: SketchGraph = SketchGraph(
        **{
            **response.model_dump(),
            "edges": (changed,),
        },
        sources=sources,
    )
    before: str = project_sketch(original)
    after: str = project_sketch(revision)
    assert before != after
    assert "Условие<U+003A> Данные источника" in after
    assert "готовы к передаче" in after.replace(r"\n", " ")
    assert original.edges[0].condition == ""
    assert revision.edges[0].evidence == original.edges[0].evidence
    assert revision.sources == original.sources
    assert "legend bottom" in after
    assert "skinparam legendBackgroundColor #E4F6ED" in after
    arrow: str = next(line for line in after.splitlines() if " -[#" in line)
    assert "Условие" not in arrow
    assert "title " not in after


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
    with pytest.raises(StructuredGenerationFailure) as raised:
        await agent_fixture(model, limits=limits).generate_sketch(
            context_fixture(), SketchKind.DATA_FLOW, "Покажи данные"
        )
    assert raised.value.reason == StructuredErrorCode.DEADLINE_EXCEEDED


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("defect", "diagnostic"),
    [
        ("quote", "nodes.0.evidence.0.quote: quote_not_in_referenced_source"),
        ("reference", "nodes.0.evidence.0.ref: unknown_source_ref"),
        ("source", "edges.0.source: edge_source_not_in_nodes"),
        ("target", "edges.0.target: edge_target_not_in_nodes"),
        ("read", "edges.0.kind: read_direction_must_be_data_to_consumer"),
        ("write", "edges.0.kind: write_direction_must_be_producer_to_data"),
    ],
)
async def test_graph_correction_identifies_exact_field_without_echoing_input(
    defect: str, diagnostic: str
) -> None:
    response: SketchResponse = response_fixture()
    node: SketchNode = response.nodes[0]
    edge: SketchEdge = response.edges[0]
    if defect in {"quote", "reference"}:
        citation: SketchEvidence = SketchEvidence(
            ref="S999" if defect == "reference" else "S1",
            quote="UNTRUSTED_MODEL_SECRET" if defect == "quote" else SOURCE_TEXT,
        )
        node = SketchNode(**{**node.model_dump(), "evidence": (citation,)})
    elif defect in {"source", "target"}:
        edge = SketchEdge(**{**edge.model_dump(), defect: "untrusted_secret_key"})
    else:
        edge = SketchEdge(**{**edge.model_dump(), "kind": SketchEdgeKind(defect)})
    invalid: SketchResponse = SketchResponse(
        **{
            **response.model_dump(),
            "nodes": (node, response.nodes[1]),
            "edges": (edge,),
        }
    )
    model: ScriptedModel = ScriptedModel([invalid.model_dump_json(), response.model_dump_json()])
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context_fixture(), SketchKind.DATA_FLOW, "Покажи данные"
    )
    assert result.edges == response.edges
    assert len(model.requests) == 2
    feedback: str = model.requests[1].messages[-1].content
    assert f"Diagnostic data: {json.dumps(diagnostic)}" in feedback
    assert "UNTRUSTED_MODEL_SECRET" not in feedback
    assert "untrusted_secret_key" not in feedback
    assert SOURCE_TEXT not in feedback
    with pytest.raises(ValidationError, match=diagnostic.split(": ", 1)[1]):
        SketchGraph(**invalid.model_dump(), sources=sketch_sources(context_fixture()))


@pytest.mark.anyio
@pytest.mark.parametrize(
    "port",
    [
        "443",
        " 8443 ",
        "порт 443",
        "Port: 8443",
        "TCP port 8443",
        "UDP 5353",
        "443/TCP",
        "порт TCP 8443",
    ],
    ids=["numeric", "spaced", "cyrillic", "english", "tcp", "udp", "suffix", "mixed"],
)
async def test_new_generation_corrects_bare_port_in_security_without_rejecting_history(
    port: str,
) -> None:
    source_text: str = SOURCE_TEXT + " Канал защищён TLS; транспортный порт не указан."
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S1", quote=source_text),)
    response: SketchResponse = response_fixture()
    old_edge: SketchEdge = SketchEdge(
        **{
            **response.edges[0].model_dump(),
            "security": port,
            "evidence": evidence,
        }
    )
    historical: SketchGraph = SketchGraph(
        **{
            **response.model_dump(),
            "edges": (old_edge,),
        },
        sources=sketch_sources(context_fixture(source_text)),
    )
    assert SketchGraph.model_validate_json(historical.model_dump_json()).edges[0].security == port
    assert project_sketch(historical)
    corrected_edge: SketchEdge = SketchEdge(
        **{
            **old_edge.model_dump(),
            "protocol": "HTTPS",
            "security": "TLS",
        }
    )
    invalid: SketchResponse = SketchResponse(
        **{
            **response.model_dump(),
            "edges": (old_edge,),
        }
    )
    corrected: SketchResponse = SketchResponse(
        **{
            **response.model_dump(),
            "edges": (corrected_edge,),
        }
    )
    model: ScriptedModel = ScriptedModel([invalid.model_dump_json(), corrected.model_dump_json()])
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context_fixture(source_text), SketchKind.DATA_FLOW, "Уточни защиту канала", historical
    )
    assert result.edges[0].security == "TLS"
    assert result.edges[0].protocol == "HTTPS"
    assert result.edges[0].evidence == historical.edges[0].evidence
    assert historical.edges[0].security == port
    assert len(model.requests) == 2
    feedback: str = model.requests[1].messages[-1].content
    assert "edges.0.security: security_is_bare_port_put_documented_port_in_protocol" in feedback
    assert source_text not in feedback


@pytest.mark.anyio
async def test_eight_k_context_revision_omits_redundant_origins_and_preserves_history() -> None:
    context: SketchGenerationContext = context_fixture(SOURCE_TEXT + "\n" + "Дополнение. " * 250)
    response: SketchResponse = response_fixture()
    revised: SketchResponse = SketchResponse(
        **{**response.model_dump(), "title": "Уточнённый поток"}
    )
    model: ScriptedModel = ScriptedModel([response.model_dump_json(), revised.model_dump_json()])
    agent: SketchGenerationAgent = SketchGenerationAgent(
        StructuredOutputGenerator(
            model,
            GenerationPolicy(1, 10, 1, 2, 0, 6000),
            LangChainTokenCounter(2, chat_prompt=False),
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
        ),
        ModelProfile("fake", StructuredMode.JSON_TEXT, 8192, 2000, 256),
        SketchGenerationPolicy(2, 10, 5, 0, 1),
    )
    historical: SketchGraph = await agent.generate_sketch(context, response.kind, "Покажи поток")
    before: str = historical.model_dump_json()
    result: SketchGraph = await agent.generate_sketch(
        context, historical.kind, "Уточни заголовок", historical
    )
    assert result.title == "Уточнённый поток"
    assert result.nodes == historical.nodes
    assert result.edges == historical.edges
    assert historical.model_dump_json() == before
    assert historical.sources[0].pin is not None
    assert historical.sources[0].pin.quote == context.source_fragments[0].text
    assert len(model.requests) == 2
    payload: dict[str, object] = json.loads(model.requests[1].messages[1].content)
    assert payload["previous_graph"] == historical.model_dump(mode="json", exclude={"sources"})
    assert payload["previous_source_refs"] == {"S1": "S1"}
    assert payload["sources"] == [
        {"ref": "S1", "text": context.source_fragments[0].text, "subject": None}
    ]
    assert str(historical.sources[0].pin.document_id) not in model.requests[1].messages[1].content


@pytest.mark.parametrize("same_origin", [True, False])
def test_revision_source_alias_map_uses_identity_instead_of_historical_alias(
    same_origin: bool,
) -> None:
    context: SketchGenerationContext = context_fixture()
    response: SketchResponse = response_fixture()
    original: SketchSource = sketch_sources(context)[0]
    historical: SketchGraph = SketchGraph(**response.model_dump(), sources=(original,))
    before: str = historical.model_dump_json()
    assert original.pin is not None
    current: SketchSource = SketchSource(
        **{
            **original.model_dump(),
            "ref": "S7",
            "pin": original.pin if same_origin else replace(original.pin, id=NAMESPACE),
        }
    )
    messages: tuple[StructuredMessage, ...] = sketch_messages(
        context, historical.kind, "Уточни поток", (current,), historical
    )
    payload: dict[str, object] = json.loads(messages[1].content)
    assert payload["previous_source_refs"] == {"S1": "S7" if same_origin else None}
    assert payload["previous_graph"] == historical.model_dump(mode="json", exclude={"sources"})
    assert historical.model_dump_json() == before


@pytest.mark.anyio
@pytest.mark.parametrize(
    "security", ["TLS 1.3", "mTLS; port 8443", "IPsec", "AES-256", "HTTPS (TLS) / TCP 443"]
)
async def test_generation_preserves_protection_text_containing_transport_details(
    security: str,
) -> None:
    source_text: str = SOURCE_TEXT + " Защита канала: " + security
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S1", quote=source_text),)
    response: SketchResponse = response_fixture()
    edge: SketchEdge = SketchEdge(
        **{
            **response.edges[0].model_dump(),
            "security": security,
            "evidence": evidence,
        }
    )
    response = SketchResponse(**{**response.model_dump(), "edges": (edge,)})
    model: ScriptedModel = ScriptedModel([response.model_dump_json()])
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context_fixture(source_text), response.kind, "Покажи защиту"
    )
    assert result.edges[0].security == security
    assert len(model.requests) == 1


def transport_context_response(
    quote: str, owner: Literal["edge", "source", "target", "unrelated", "wrong_ref"]
) -> tuple[SketchGenerationContext, SketchResponse]:
    context: SketchGenerationContext = context_fixture()
    fragment: ContextFragment = replace(
        context.source_fragments[0], fragment_id=uuid5(NAMESPACE, "transport-pair"), text=quote
    )
    context = replace(context, source_fragments=(*context.source_fragments, fragment))
    response: SketchResponse = response_fixture()
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S2", quote=quote),)
    nodes: list[SketchNode] = list(response.nodes)
    if owner in {"source", "target"}:
        index: int = 0 if owner == "source" else 1
        nodes[index] = SketchNode(**{**nodes[index].model_dump(), "evidence": evidence})
    elif owner == "unrelated":
        nodes.append(
            SketchNode(
                **{
                    **nodes[0].model_dump(),
                    "id": "unrelated",
                    "label": "Other participant",
                    "evidence": evidence,
                }
            )
        )
    elif owner == "wrong_ref":
        evidence = (SketchEvidence(ref="S1", quote=quote),)
    edge: SketchEdge = SketchEdge(
        **{
            **response.edges[0].model_dump(),
            "security": "8443",
            "evidence": evidence if owner in {"edge", "wrong_ref"} else response.edges[0].evidence,
        }
    )
    return context, SketchResponse(
        **{**response.model_dump(), "nodes": tuple(nodes), "edges": (edge,)}
    )


@pytest.mark.parametrize("owner", ["edge", "source", "target"])
@pytest.mark.parametrize(
    ("protocol", "security"),
    [("HTTPS", "порт 8443"), ("HTTPS/8443", "8443"), ("HTTPS/8443/8443", "port 8443/8443")],
)
def test_transport_representation_uses_one_verified_local_pair_without_mutating_inputs(
    owner: Literal["edge", "source", "target"], protocol: str, security: str
) -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response("Interface: HTTPS/8443.", owner)
    edge: SketchEdge = SketchEdge(
        **{**response.edges[0].model_dump(), "protocol": protocol, "security": security}
    )
    response = SketchResponse(**{**response.model_dump(), "edges": (edge,)})
    sources: tuple[SketchSource, ...] = sketch_sources(context)
    historical: SketchGraph = SketchGraph(**response.model_dump(), sources=sources)
    before_history: str = historical.model_dump_json()
    before_response: str = response.model_dump_json()
    result: SketchGraph = validated_sketch(response, context, response.kind, sources, historical)
    assert result.edges[0].protocol == "HTTPS/8443"
    assert result.edges[0].security == ""
    assert result.edges[0].evidence == response.edges[0].evidence
    assert result.nodes == response.nodes
    assert historical.model_dump_json() == before_history
    assert response.model_dump_json() == before_response


@pytest.mark.anyio
async def test_structured_generation_stores_canonical_transport_without_an_extra_model_call() -> (
    None
):
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response("Interface HTTPS port 8443.", "target")
    model: ScriptedModel = ScriptedModel([response.model_dump_json()])
    result: SketchGraph = await agent_fixture(model).generate_sketch(
        context, response.kind, "Покажи поток"
    )
    assert result.edges[0].protocol == "HTTPS/8443"
    assert result.edges[0].security == ""
    assert len(model.requests) == 1
    assert SketchGraph.model_validate_json(result.model_dump_json()) == result


@pytest.mark.parametrize(
    ("quote", "owner"),
    [
        ("Interface HTTPS.", "edge"),
        ("Port 8443.", "edge"),
        ("Interface AMQP/8443.", "edge"),
        ("Interface HTTPS/9443.", "edge"),
        ("Interfaces HTTPS/9443 and AMQP/8443.", "edge"),
        ("Interface HTTPS/8443.", "unrelated"),
        ("Interface HTTPS/8443.", "wrong_ref"),
    ],
)
def test_unsubstantiated_transport_still_requires_indexed_correction(
    quote: str, owner: Literal["edge", "unrelated", "wrong_ref"]
) -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response(quote, owner)
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == (
        "edges.0.evidence.0.quote" if owner == "wrong_ref" else "edges.0.security"
    )


@pytest.mark.parametrize(
    ("protocol", "security"),
    [("", "8443"), ("HTTPS/9443", "8443"), ("HTTPS", "8443/443"), ("HTTPS", "-8443")],
)
def test_canonicalization_never_infers_missing_or_conflicting_transport(
    protocol: str, security: str
) -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response("Interface HTTPS/8443.", "edge")
    edge: SketchEdge = SketchEdge(
        **{**response.edges[0].model_dump(), "protocol": protocol, "security": security}
    )
    response = SketchResponse(**{**response.model_dump(), "edges": (edge,)})
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "edges.0.security"


def test_protocol_and_port_in_different_quotes_cannot_be_combined() -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response("Interface HTTPS.", "edge")
    fragment: ContextFragment = replace(
        context.source_fragments[0], fragment_id=uuid5(NAMESPACE, "port-only"), text="Port 8443."
    )
    context = replace(context, source_fragments=(*context.source_fragments, fragment))
    node: SketchNode = SketchNode(
        **{
            **response.nodes[0].model_dump(),
            "evidence": (SketchEvidence(ref="S3", quote="Port 8443."),),
        }
    )
    response = SketchResponse(**{**response.model_dump(), "nodes": (node, response.nodes[1])})
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "edges.0.security"


def test_competing_protocol_pairs_cannot_supply_another_protocols_port() -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response("Interfaces HTTPS/8443 and AMQP/443.", "edge")
    edge: SketchEdge = SketchEdge(**{**response.edges[0].model_dump(), "security": "443"})
    response = SketchResponse(**{**response.model_dump(), "edges": (edge,)})
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "edges.0.security"


def test_uncited_part_of_source_cannot_corroborate_transport_pair() -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response("Interface HTTPS/8443.", "edge")
    evidence: tuple[SketchEvidence, ...] = (SketchEvidence(ref="S2", quote="Interface HTTPS"),)
    edge: SketchEdge = SketchEdge(**{**response.edges[0].model_dump(), "evidence": evidence})
    response = SketchResponse(**{**response.model_dump(), "edges": (edge,)})
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "edges.0.security"


@pytest.mark.parametrize("ambiguous", [False, True])
def test_historical_pin_rejects_version_substitution_and_duplicate_origins(ambiguous: bool) -> None:
    context: SketchGenerationContext = context_fixture()
    original: SketchSource = sketch_sources(context)[0]
    assert original.pin is not None
    historical: SketchGraph = SketchGraph(**response_fixture().model_dump(), sources=(original,))
    other: SketchSource = SketchSource(
        ref="S2",
        text=original.text,
        pin=original.pin if ambiguous else replace(original.pin, version_id=UUID(int=8)),
    )
    messages: tuple[StructuredMessage, ...] = sketch_messages(
        context, historical.kind, "{}", (original, other) if ambiguous else (other,), historical
    )
    assert json.loads(messages[1].content)["previous_source_refs"] == {"S1": None}
