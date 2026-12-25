import re
from uuid import UUID

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from solution_architect_ai.application.errors.sketch_errors import SketchGraphViolation
from solution_architect_ai.application.internal.models.sketch_agent_models import SketchResponse
from solution_architect_ai.application.internal.validation.requirement_mentions import (
    unknown_requirement_codes,
)
from solution_architect_ai.application.internal.validation.sketch_catalog_roles import (
    validate_catalog_roles,
)
from solution_architect_ai.application.internal.validation.sketch_transport import (
    canonicalize_transport,
    is_port_only_security,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchEdge,
    SketchEdgeKind,
    SketchGraph,
    SketchKind,
    SketchNode,
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    DocumentSketchSource,
    SketchGenerationContext,
)
from solution_architect_ai.domain.architecture.common import SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureObject


def validated_sketch(
    response: SketchResponse,
    context: SketchGenerationContext,
    kind: SketchKind,
    sources: tuple[SketchSource, ...],
    previous_graph: SketchGraph | None,
) -> SketchGraph:
    if response.kind != kind:
        raise EvidenceValidationFailure("kind", "different_requested_sketch_kind")
    graph: SketchGraph = canonicalize_transport(_validated_graph(response, sources))
    _validate_prose(graph)
    _validate_transport_metadata(graph.edges)
    if kind == SketchKind.DATA_FLOW and any(
        edge.kind == SketchEdgeKind.CALL for edge in graph.edges
    ):
        raise EvidenceValidationFailure("edges.kind", "data_flow_must_show_data_direction")
    if kind == SketchKind.INTERSYSTEM and not any(
        edge.kind == SketchEdgeKind.CALL for edge in graph.edges
    ):
        raise EvidenceValidationFailure("edges.kind", "intersystem_requires_call_initiation")
    objects: dict[UUID, ArchitectureObject] = {
        record.id: record for record in context.model.objects
    }
    aliases: dict[str, SketchSource] = {source.ref: source for source in sources}
    node: SketchNode
    for node in graph.nodes:
        _validate_existing(node, objects, aliases)
        if previous_graph is not None:
            _validate_stable_node(node, previous_graph)
    validate_catalog_roles(graph, context.model)
    if previous_graph is not None:
        _validate_stable_edges(graph, previous_graph)
    return _visible_graph(graph, preview=isinstance(context.source, DocumentSketchSource))


def _visible_graph(graph: SketchGraph, *, preview: bool) -> SketchGraph:
    # The temporary BRD sketch illustrates documented paths. Only editable chat
    # sketches need to retain unconnected participants between iterations.
    endpoints: set[str] = {key for edge in graph.edges for key in (edge.source, edge.target)}
    nodes: tuple[SketchNode, ...] = tuple(
        node for node in graph.nodes if not preview or node.id in endpoints
    )
    items: tuple[SketchNode | SketchEdge, ...] = (*nodes, *graph.edges)
    used: set[str] = {citation.ref for item in items for citation in item.evidence}
    return SketchGraph(
        title=graph.title,
        kind=graph.kind,
        nodes=nodes,
        edges=graph.edges,
        notes=graph.notes,
        sources=tuple(source for source in graph.sources if source.ref in used),
    )


def _validate_prose(graph: SketchGraph) -> None:
    text: str = "\n".join(
        (
            graph.title,
            *graph.notes,
            *(node.label + "\n" + node.description for node in graph.nodes),
            *(edge.label + "\n" + edge.purpose + "\n" + edge.condition for edge in graph.edges),
        )
    )
    if re.search(r"(?:\[|\()\s*S[0-9]+\b", text, re.I) or unknown_requirement_codes(
        text, (source.text for source in graph.sources)
    ):
        raise EvidenceValidationFailure(
            "prose",
            "unverified_sketch_prose",
            rule="unknown_reference",
            feedback="Do not put source aliases or undeclared requirement numbers in visible text. Keep references in evidence only.",
        )


def _validate_existing(
    node: SketchNode,
    objects: dict[UUID, ArchitectureObject],
    sources: dict[str, SketchSource],
) -> None:
    if node.existing_object_id is None:
        return
    existing: ArchitectureObject | None = objects.get(node.existing_object_id)
    if existing is None or existing.kind.value != node.kind.value:
        raise EvidenceValidationFailure("nodes.existing_object_id", "unknown_or_wrong_kind_object")
    subjects: tuple[SubjectRef | None, ...] = tuple(
        sources[citation.ref].subject for citation in node.evidence
    )
    if not any(
        subject is not None and subject.kind == SubjectKind.OBJECT and subject.id == existing.id
        for subject in subjects
    ):
        raise EvidenceValidationFailure("nodes.evidence", "existing_object_source_not_cited")


def _validate_stable_node(node: SketchNode, previous: SketchGraph) -> None:
    old: SketchNode
    for old in previous.nodes:
        same_entity: bool = (
            node.existing_object_id is not None
            and node.existing_object_id == old.existing_object_id
        ) or (node.kind == old.kind and node.label.casefold() == old.label.casefold())
        if same_entity and node.id != old.id:
            raise EvidenceValidationFailure("nodes.id", "preserve_existing_participant_id")


def _validate_stable_edges(graph: SketchGraph, previous: SketchGraph) -> None:
    edge: SketchEdge
    old: SketchEdge
    for edge in graph.edges:
        for old in previous.edges:
            if (edge.source, edge.target, edge.kind, edge.label) == (
                old.source,
                old.target,
                old.kind,
                old.label,
            ) and edge.id != old.id:
                raise EvidenceValidationFailure("edges.id", "preserve_existing_relationship_id")


def _validated_graph(
    response: SketchResponse | SketchGraph, sources: tuple[SketchSource, ...]
) -> SketchGraph:
    try:
        return SketchGraph(**response.model_dump(exclude={"sources"}), sources=sources)
    except ValidationError as error:
        detail: ErrorDetails
        for detail in error.errors(include_input=False, include_url=False):
            cause: object = detail.get("ctx", {}).get("error")
            if isinstance(cause, SketchGraphViolation):
                raise EvidenceValidationFailure(
                    cause.field_path,
                    cause.reason.value,
                    rule=cause.reason.value,
                ) from None
        raise EvidenceValidationFailure("$", "sketch_graph_schema_invalid") from None


def _validate_transport_metadata(edges: tuple[SketchEdge, ...]) -> None:
    edge: SketchEdge
    index: int
    for index, edge in enumerate(edges):
        security: str = edge.security.strip()
        if is_port_only_security(security):
            raise EvidenceValidationFailure(
                f"edges.{index}.security",
                "security_is_bare_port_put_documented_port_in_protocol",
            )
