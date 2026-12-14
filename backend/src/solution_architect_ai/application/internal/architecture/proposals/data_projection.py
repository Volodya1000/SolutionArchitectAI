"""Shared deterministic catalog, matrix and directed graph projections."""

from uuid import UUID

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
)
from solution_architect_ai.application.internal.architecture.export.catalogs import data_page
from solution_architect_ai.application.internal.architecture.sources.proposal_source import (
    source_view,
)
from solution_architect_ai.application.models.inbound.data_models import (
    DataDiagram,
    DataDiagramEdge,
    DataDiagramNode,
    DataEntity,
    DataFlowRow,
    DataSetRow,
    ModelData,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramSource,
    DiagramViewChoice,
    ModelObjectUsage,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin


def entity(objects: dict[UUID, ArchitectureObject], identifier: UUID | None) -> DataEntity | None:
    value: ArchitectureObject | None = objects.get(identifier) if identifier is not None else None
    return DataEntity(id=value.id, name=value.name) if value is not None else None


def _data_row(value: ArchitectureObject, objects: dict[UUID, ArchitectureObject]) -> DataSetRow:
    return DataSetRow(
        id=value.id,
        name=value.name,
        revision=value.revision,
        owner=entity(objects, value.owner_id),
        storage=entity(objects, value.storage_id),
        storage_description=attribute_text(value.attributes, "storage_description"),
        composition=attribute_text(value.attributes, "composition"),
        platform=entity(objects, value.platform_id),
        periodicity=attribute_text(value.attributes, "periodicity"),
        readiness=attribute_text(value.attributes, "readiness"),
        classification=attribute_text(value.attributes, "classification"),
        retention_period=attribute_text(value.attributes, "retention_period"),
        attributes=value.attributes,
        provenance=value.provenance,
    )


def flow_row(value: Relationship, model: ArchitectureModel) -> DataFlowRow:
    objects: dict[UUID, ArchitectureObject] = {item.id: item for item in model.objects}
    interaction: Relationship | None = next(
        (
            item
            for item in model.relationships
            if item.id == value.semantics.interaction_id
            and item.kind == RelationshipKind.INTERACTION
        ),
        None,
    )
    interface_id: UUID | None = (
        interaction.semantics.interface_id if interaction else value.semantics.interface_id
    )
    return DataFlowRow(
        id=value.id,
        name=value.name,
        revision=value.revision,
        source=DataEntity(id=value.source_id, name=objects[value.source_id].name),
        target=DataEntity(id=value.target_id, name=objects[value.target_id].name),
        data_sets=tuple(
            DataEntity(id=identifier, name=objects[identifier].name)
            for identifier in value.semantics.data_ids
        ),
        access_mode=value.semantics.access_mode,
        periodicity=attribute_text(value.attributes, "periodicity"),
        transfer_window=attribute_text(value.attributes, "transfer_window"),
        readiness=attribute_text(value.attributes, "readiness"),
        attributes=value.attributes,
        provenance=value.provenance,
        interaction_id=value.semantics.interaction_id,
        interface=entity(objects, interface_id),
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


def model_data(
    model: ArchitectureModel, source: DiagramSource, task_id: UUID, digest: str, label: str
) -> ModelData:
    objects: dict[UUID, ArchitectureObject] = {item.id: item for item in model.objects}
    flows: tuple[Relationship, ...] = tuple(
        sorted(
            (item for item in model.relationships if item.kind == RelationshipKind.DATA_FLOW),
            key=lambda item: str(item.id),
        )
    )
    endpoint_ids: set[UUID] = {
        identifier for flow in flows for identifier in (flow.source_id, flow.target_id)
    }
    return ModelData(
        task_id=task_id,
        source=source,
        revision_label=label,
        model_digest=digest,
        data_sets=tuple(
            _data_row(item, objects)
            for item in sorted(model.objects, key=lambda item: str(item.id))
            if item.kind == ObjectKind.DATA
        ),
        flows=tuple(flow_row(item, model) for item in flows),
        diagram=DataDiagram(
            nodes=tuple(
                DataDiagramNode(id=item.id, name=item.name, kind=item.kind)
                for item in sorted(model.objects, key=lambda item: str(item.id))
                if item.id in endpoint_ids
            ),
            edges=tuple(
                DataDiagramEdge(
                    id=item.id,
                    relationship_id=item.id,
                    source_id=item.source_id,
                    target_id=item.target_id,
                    label=item.name,
                    data_ids=item.semantics.data_ids,
                    access_mode=item.semantics.access_mode,
                )
                for item in flows
            ),
            views=tuple(
                DiagramViewChoice(id=view.id, name=view.name)
                for view in model.views
                if any(edge.relationship_id in {flow.id for flow in flows} for edge in view.edges)
            ),
        ),
        sources=tuple(source_view(pin) for pin in model.sources if isinstance(pin, SourcePin)),
    )


def data_html(data: ModelData) -> str:
    return data_page(data).decode()
