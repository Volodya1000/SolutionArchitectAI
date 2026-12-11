"""A-04/A-05 projections from the same authorized architecture snapshot."""

from uuid import UUID

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.data_models import (
    DataDiagramNode,
    InteractionRow,
    InterfaceRow,
    SystemRow,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramSource,
    DiagramViewChoice,
)
from solution_architect_ai.application.models.inbound.proposal_models import ProposalSource


class InteractionDiagramEdge(DTO):
    id: UUID
    relationship_id: UUID
    source_id: UUID
    target_id: UUID
    label: str
    interface_id: UUID | None
    flow_ids: tuple[UUID, ...]


class InteractionDiagram(DTO):
    nodes: tuple[DataDiagramNode, ...]
    edges: tuple[InteractionDiagramEdge, ...]
    views: tuple[DiagramViewChoice, ...]


class ModelInteractions(DTO):
    task_id: UUID
    source: DiagramSource
    revision_label: str
    model_digest: str
    systems: tuple[SystemRow, ...]
    interfaces: tuple[InterfaceRow, ...]
    interactions: tuple[InteractionRow, ...]
    diagram: InteractionDiagram
    sources: tuple[ProposalSource, ...]
