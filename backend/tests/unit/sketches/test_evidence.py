import json
from dataclasses import replace
from uuid import UUID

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
from solution_architect_ai.application.internal.agents.sketch_generation_agent import (
    SketchGenerationAgent,
)
from solution_architect_ai.application.internal.context.sketch_context import sketch_sources
from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.policies.sketch_policy import SketchGenerationPolicy
from solution_architect_ai.application.internal.prompts.sketch_prompt import sketch_messages
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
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
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    SketchGenerationContext,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
)
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.rendering.sketch_diagram_generator import (
    project_sketch,
)
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor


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
