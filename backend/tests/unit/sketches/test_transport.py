from dataclasses import replace
from typing import Literal
from uuid import uuid5

import pytest

from backend.test_helpers.sketch_generation import (
    NAMESPACE,
    SOURCE_TEXT,
    ScriptedModel,
    agent_fixture,
    context_fixture,
    response_fixture,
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
    SketchEvidence,
    SketchGraph,
    SketchNode,
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    SketchGenerationContext,
)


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
    raised: pytest.ExceptionInfo[EvidenceValidationFailure]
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
    raised: pytest.ExceptionInfo[EvidenceValidationFailure]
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
    raised: pytest.ExceptionInfo[EvidenceValidationFailure]
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "edges.0.security"


def test_competing_protocol_pairs_cannot_supply_another_protocols_port() -> None:
    context: SketchGenerationContext
    response: SketchResponse
    context, response = transport_context_response("Interfaces HTTPS/8443 and AMQP/443.", "edge")
    edge: SketchEdge = SketchEdge(**{**response.edges[0].model_dump(), "security": "443"})
    response = SketchResponse(**{**response.model_dump(), "edges": (edge,)})
    raised: pytest.ExceptionInfo[EvidenceValidationFailure]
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
    raised: pytest.ExceptionInfo[EvidenceValidationFailure]
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "edges.0.security"
