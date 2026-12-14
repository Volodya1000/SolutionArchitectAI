"""Deterministic calls and interfaces, distinct from the direction of returned data."""

from uuid import UUID

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.internal.architecture.export.catalogs import systems_page
from solution_architect_ai.application.internal.architecture.proposals.data_projection import (
    entity,
    flow_row,
)
from solution_architect_ai.application.internal.architecture.sources.proposal_source import (
    source_view,
)
from solution_architect_ai.application.models.inbound.data_models import (
    DataDiagramNode,
    DataEntity,
    InteractionRow,
    InterfaceRow,
    SystemRow,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramSource,
    DiagramViewChoice,
    ModelObjectUsage,
)
from solution_architect_ai.application.models.inbound.interaction_models import (
    InteractionDiagram,
    InteractionDiagramEdge,
    ModelInteractions,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin


def _interface_row(
    value: ArchitectureObject, objects: dict[UUID, ArchitectureObject]
) -> InterfaceRow:
    return InterfaceRow(
        id=value.id,
        name=value.name,
        revision=value.revision,
        owner=entity(objects, value.owner_id),
        protocol=attribute_text(value.attributes, "protocol"),
        port=attribute_text(value.attributes, "port"),
        security=attribute_text(value.attributes, "security"),
        attributes=value.attributes,
        provenance=value.provenance,
    )


def _interaction_row(value: Relationship, model: ArchitectureModel) -> InteractionRow:
    objects: dict[UUID, ArchitectureObject] = {item.id: item for item in model.objects}
    interface: ArchitectureObject | None = (
        objects.get(value.semantics.interface_id) if value.semantics.interface_id else None
    )
    contract: InterfaceRow | None = _interface_row(interface, objects) if interface else None
    return InteractionRow(
        id=value.id,
        name=value.name,
        revision=value.revision,
        initiator=DataEntity(id=value.source_id, name=objects[value.source_id].name),
        receiver=DataEntity(id=value.target_id, name=objects[value.target_id].name),
        interface=contract,
        protocol=contract.protocol if contract else attribute_text(value.attributes, "protocol"),
        port=contract.port if contract else attribute_text(value.attributes, "port"),
        security=contract.security if contract else attribute_text(value.attributes, "security"),
        mode=attribute_text(value.attributes, "mode"),
        attributes=value.attributes,
        provenance=value.provenance,
        flows=tuple(
            flow_row(flow, model)
            for flow in sorted(model.relationships, key=lambda item: str(item.id))
            if flow.kind == RelationshipKind.DATA_FLOW and flow.semantics.interaction_id == value.id
        ),
        usages=tuple(
            ModelObjectUsage(
                view_id=view.id,
                view_name=view.name,
                instance_id=edge.id,
                label=edge.label_override or value.name,
            )
            for view in model.views
            for edge in view.edges
            if edge.relationship_id == value.id
        ),
    )


def model_interactions(
    model: ArchitectureModel, source: DiagramSource, task_id: UUID, digest: str, label: str
) -> ModelInteractions:
    objects: dict[UUID, ArchitectureObject] = {item.id: item for item in model.objects}
    interactions: tuple[InteractionRow, ...] = tuple(
        _interaction_row(item, model)
        for item in sorted(model.relationships, key=lambda item: str(item.id))
        if item.kind == RelationshipKind.INTERACTION
    )
    endpoints: set[UUID] = {
        identifier for item in interactions for identifier in (item.initiator.id, item.receiver.id)
    }
    return ModelInteractions(
        task_id=task_id,
        source=source,
        revision_label=label,
        model_digest=digest,
        systems=tuple(
            SystemRow(
                id=item.id,
                name=item.name,
                kind=item.kind,
                revision=item.revision,
                owner=entity(objects, item.owner_id),
                attributes=item.attributes,
                provenance=item.provenance,
            )
            for item in sorted(model.objects, key=lambda item: str(item.id))
            if item.kind
            in {ObjectKind.SYSTEM, ObjectKind.COMPONENT, ObjectKind.PLATFORM, ObjectKind.ACTOR}
        ),
        interfaces=tuple(
            _interface_row(item, objects)
            for item in sorted(model.objects, key=lambda item: str(item.id))
            if item.kind == ObjectKind.INTERFACE
        ),
        interactions=interactions,
        diagram=InteractionDiagram(
            nodes=tuple(
                DataDiagramNode(id=item.id, name=item.name, kind=item.kind)
                for item in sorted(model.objects, key=lambda item: str(item.id))
                if item.id in endpoints
            ),
            edges=tuple(
                InteractionDiagramEdge(
                    id=item.id,
                    relationship_id=item.id,
                    source_id=item.initiator.id,
                    target_id=item.receiver.id,
                    label=item.name,
                    interface_id=item.interface.id if item.interface else None,
                    flow_ids=tuple(flow.id for flow in item.flows),
                )
                for item in interactions
            ),
            views=tuple(
                DiagramViewChoice(id=view.id, name=view.name)
                for view in model.views
                if any(
                    edge.relationship_id == item.id for edge in view.edges for item in interactions
                )
            ),
        ),
        sources=tuple(source_view(pin) for pin in model.sources if isinstance(pin, SourcePin)),
    )


def interactions_html(data: ModelInteractions) -> str:
    return systems_page(data).decode()
