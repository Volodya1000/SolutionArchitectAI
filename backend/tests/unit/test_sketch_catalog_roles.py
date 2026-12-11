from dataclasses import replace
from typing import Final
from uuid import UUID

import pytest

from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.context.sketch_context import sketch_sources
from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.internal.validation.sketch_validation import validated_sketch
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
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
from solution_architect_ai.application.models.outbound.sketch_models import SketchGenerationContext
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
)
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator

PROVENANCE: Final[Provenance] = Provenance("manual", "Architect")
HOST: Final[ArchitectureObject] = ArchitectureObject(
    UUID(int=1), "Nebula", ObjectKind.PLATFORM, PROVENANCE, alias="Runtime estate"
)
WORKER: Final[ArchitectureObject] = ArchitectureObject(
    UUID(int=2), "Worker B", ObjectKind.COMPONENT, PROVENANCE, platform_id=HOST.id
)
PROVIDER: Final[ArchitectureObject] = ArchitectureObject(
    UUID(int=3), "Directory C", ObjectKind.SYSTEM, PROVENANCE
)
INTERFACE: Final[ArchitectureObject] = ArchitectureObject(
    UUID(int=4), "Directory API", ObjectKind.INTERFACE, PROVENANCE, owner_id=PROVIDER.id
)
REQUEST: Final[Relationship] = Relationship(
    UUID(int=5),
    "Directory request",
    RelationshipKind.INTERACTION,
    WORKER.id,
    PROVIDER.id,
    PROVENANCE,
    semantics=RelationshipSemantics(interface_id=INTERFACE.id),
)


def role_context(relationship: Relationship = REQUEST) -> SketchGenerationContext:
    return SketchGenerationContext(
        task_id=UUID(int=8),
        source=DraftDiagramSource(version=1, digest="a" * 64),
        revision_label="Draft 1",
        model_digest="a" * 64,
        model=ArchitectureModel(
            UUID(int=9),
            "Unrelated catalogue",
            objects=(HOST, WORKER, PROVIDER, INTERFACE),
            relationships=(relationship,),
        ),
    )


def catalogue_evidence(
    context: SketchGenerationContext, identity: UUID, quote: str
) -> tuple[SketchEvidence, ...]:
    source: SketchSource = next(
        item
        for item in sketch_sources(context)
        if item.subject is not None and item.subject.id == identity
    )
    return (SketchEvidence(ref=source.ref, quote=quote),)


def role_response(
    context: SketchGenerationContext,
    source: ArchitectureObject = WORKER,
    target: ArchitectureObject = PROVIDER,
    edge_kind: SketchEdgeKind = SketchEdgeKind.CALL,
) -> SketchResponse:
    relationship: Relationship = context.model.relationships[0]
    nodes: tuple[SketchNode, ...] = tuple(
        SketchNode(
            id=key,
            label=record.name,
            kind=SketchNodeKind(record.kind.value),
            description="Catalogued participant",
            existing_object_id=record.id,
            evidence=catalogue_evidence(context, record.id, record.name),
        )
        for key, record in (("origin", source), ("destination", target))
    )
    return SketchResponse(
        kind=SketchKind.INTERSYSTEM if edge_kind == SketchEdgeKind.CALL else SketchKind.DATA_FLOW,
        title="Grounded roles",
        nodes=nodes,
        edges=(
            SketchEdge(
                id="request",
                source="origin",
                target="destination",
                kind=edge_kind,
                label=relationship.name,
                evidence=catalogue_evidence(context, relationship.id, relationship.name),
            ),
        ),
        notes=(),
    )


@pytest.mark.parametrize("label", [HOST.name, " runtime ESTATE "])
def test_new_participant_cannot_impersonate_a_catalogue_platform(label: str) -> None:
    context: SketchGenerationContext = role_context()
    response: SketchResponse = role_response(context, source=HOST)
    node: SketchNode = SketchNode(
        **{
            **response.nodes[0].model_dump(),
            "label": label,
            "kind": SketchNodeKind.COMPONENT,
            "existing_object_id": None,
        }
    )
    response = SketchResponse(**{**response.model_dump(), "nodes": (node, response.nodes[1])})
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "nodes.0.existing_object_id"
    assert raised.value.reason == "catalog_participant_requires_matching_identity"


@pytest.mark.parametrize("source", [HOST, PROVIDER])
def test_catalogued_request_cannot_move_initiation_to_host_or_provider(
    source: ArchitectureObject,
) -> None:
    context: SketchGenerationContext = role_context()
    target: ArchitectureObject = WORKER if source == PROVIDER else PROVIDER
    response: SketchResponse = role_response(context, source=source, target=target)
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), None)
    assert raised.value.field_path == "edges.0.source"
    assert raised.value.reason == "catalog_relationship_source_mismatch"


@pytest.mark.parametrize("target", [PROVIDER, INTERFACE])
def test_call_can_target_documented_provider_or_its_owned_interface(
    target: ArchitectureObject,
) -> None:
    context: SketchGenerationContext = role_context()
    response: SketchResponse = role_response(context, target=target)
    result: SketchGraph = validated_sketch(
        response, context, response.kind, sketch_sources(context), None
    )
    assert result.nodes[0].existing_object_id == WORKER.id
    assert result.nodes[1].existing_object_id == target.id
    assert result.edges == response.edges


def test_platform_can_initiate_when_the_typed_catalogue_explicitly_assigns_that_role() -> None:
    context: SketchGenerationContext = role_context(replace(REQUEST, source_id=HOST.id))
    response: SketchResponse = role_response(context, source=HOST)
    result: SketchGraph = validated_sketch(
        response, context, response.kind, sketch_sources(context), None
    )
    assert result.nodes[0].kind == SketchNodeKind.PLATFORM
    assert result.nodes[0].existing_object_id == HOST.id


def test_returned_data_may_run_opposite_to_a_cited_request() -> None:
    context: SketchGenerationContext = role_context()
    response: SketchResponse = role_response(
        context, source=PROVIDER, target=WORKER, edge_kind=SketchEdgeKind.FLOW
    )
    result: SketchGraph = validated_sketch(
        response, context, response.kind, sketch_sources(context), None
    )
    assert result.nodes[0].existing_object_id == PROVIDER.id
    assert result.nodes[1].existing_object_id == WORKER.id


def test_catalogued_data_recipient_cannot_be_replaced_by_its_host() -> None:
    relationship: Relationship = replace(
        REQUEST,
        kind=RelationshipKind.DATA_FLOW,
        source_id=PROVIDER.id,
        target_id=WORKER.id,
        semantics=RelationshipSemantics(),
    )
    context: SketchGenerationContext = role_context(relationship)
    response: SketchResponse = role_response(
        context, source=PROVIDER, target=HOST, edge_kind=SketchEdgeKind.FLOW
    )
    historical: SketchGraph = SketchGraph(**response.model_dump(), sources=sketch_sources(context))
    before: str = historical.model_dump_json()
    with pytest.raises(EvidenceValidationFailure) as raised:
        validated_sketch(response, context, response.kind, sketch_sources(context), historical)
    assert raised.value.field_path == "edges.0.target"
    assert raised.value.reason == "catalog_relationship_target_mismatch"
    assert SketchGraph.model_validate_json(before).model_dump_json() == before
    assert context.model.relationships == (relationship,)


def test_alternative_route_can_use_independent_facts_and_preserve_the_old_sketch() -> None:
    text: str = "Worker B may use Nebula's management API for the proposed alternative."
    context: SketchGenerationContext = replace(
        role_context(),
        source_fragments=(
            ContextFragment(
                file_id=UUID(int=20),
                version_id=UUID(int=21),
                sha256="b" * 64,
                fragment_id=UUID(int=22),
                locator=SourceLocator(LocatorKind.LINES, 1, 1),
                text=text,
                offset=0,
            ),
        ),
    )
    sources: tuple[SketchSource, ...] = sketch_sources(context)
    original: SketchResponse = role_response(context)
    historical: SketchGraph = SketchGraph(**original.model_dump(), sources=sources)
    before: str = historical.model_dump_json()
    alternative: SketchResponse = role_response(context, target=HOST)
    target: SketchNode = SketchNode(**{**alternative.nodes[1].model_dump(), "id": "runtime"})
    edge: SketchEdge = SketchEdge(
        **{
            **alternative.edges[0].model_dump(),
            "id": "management_request",
            "target": target.id,
            "label": "Proposed management API route",
            "evidence": (SketchEvidence(ref=sources[0].ref, quote=text),),
        }
    )
    alternative = SketchResponse(
        **{
            **alternative.model_dump(),
            "nodes": (alternative.nodes[0], target),
            "edges": (edge,),
        }
    )
    result: SketchGraph = validated_sketch(
        alternative, context, alternative.kind, sources, historical
    )
    assert result.nodes[1].existing_object_id == HOST.id
    assert result.edges == (edge,)
    assert historical.model_dump_json() == before
    assert context.model.relationships == (REQUEST,)
