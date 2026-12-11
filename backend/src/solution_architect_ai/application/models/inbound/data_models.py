"""A-02 and A-03 projections of one authorized immutable architecture snapshot."""

from typing import Literal
from uuid import UUID

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramSource,
    DiagramViewChoice,
    ModelObjectUsage,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalSource
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import AccessMode, Attribute, ObjectKind
from solution_architect_ai.domain.architecture.requirements import SourcePin


class DataEntity(DTO):
    id: UUID
    name: str


class DataSetRow(DTO):
    id: UUID
    name: str
    revision: int
    owner: DataEntity | None
    storage: DataEntity | None
    storage_description: str | None
    composition: str | None
    platform: DataEntity | None
    periodicity: str | None
    readiness: str | None
    classification: str | None
    retention_period: str | None
    attributes: tuple[Attribute, ...]
    provenance: Provenance


class DataFlowRow(DTO):
    id: UUID
    name: str
    revision: int
    source: DataEntity
    target: DataEntity
    data_sets: tuple[DataEntity, ...]
    access_mode: AccessMode
    periodicity: str | None
    transfer_window: str | None
    readiness: str | None
    attributes: tuple[Attribute, ...]
    provenance: Provenance
    usages: tuple[ModelObjectUsage, ...]
    interaction_id: UUID | None = None
    interface: DataEntity | None = None


class SystemRow(DataEntity):
    kind: ObjectKind
    revision: int
    owner: DataEntity | None
    attributes: tuple[Attribute, ...]
    provenance: Provenance


class InterfaceRow(DataEntity):
    revision: int
    owner: DataEntity | None
    protocol: str | None
    port: str | None
    security: str | None
    attributes: tuple[Attribute, ...]
    provenance: Provenance


class InteractionRow(DataEntity):
    revision: int
    initiator: DataEntity
    receiver: DataEntity
    interface: InterfaceRow | None
    protocol: str | None
    port: str | None
    security: str | None
    mode: str | None
    attributes: tuple[Attribute, ...]
    provenance: Provenance
    flows: tuple[DataFlowRow, ...]
    usages: tuple[ModelObjectUsage, ...]


class DataDiagramNode(DataEntity):
    kind: ObjectKind


class DataDiagramEdge(DTO):
    id: UUID
    relationship_id: UUID
    source_id: UUID
    target_id: UUID
    label: str
    data_ids: tuple[UUID, ...]
    access_mode: AccessMode


class DataDiagram(DTO):
    nodes: tuple[DataDiagramNode, ...]
    edges: tuple[DataDiagramEdge, ...]
    views: tuple[DiagramViewChoice, ...]


class ModelData(DTO):
    task_id: UUID
    source: DiagramSource
    revision_label: str
    model_digest: str
    data_sets: tuple[DataSetRow, ...]
    flows: tuple[DataFlowRow, ...]
    diagram: DataDiagram
    sources: tuple[ProposalSource, ...]


class ModelDataDiscussion(DTO):
    source: DiagramSource
    model_digest: str
    revision_label: str
    subject_id: UUID
    view_id: UUID
    title: str
    data_sets: tuple[DataSetRow, ...]
    flows: tuple[DataFlowRow, ...]
    sources: tuple[SourcePin, ...]
    design_scope: Literal["data_flows", "interactions"] = "data_flows"
    interactions: tuple[InteractionRow, ...] = ()
    interfaces: tuple[InterfaceRow, ...] = ()
