from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID


class ObjectKind(StrEnum):
    SYSTEM = "system"
    COMPONENT = "component"
    PLATFORM = "platform"
    ACTOR = "actor"
    DATA = "data"
    INTERFACE = "interface"


class RelationshipKind(StrEnum):
    DATA_FLOW = "data_flow"
    INTERACTION = "interaction"
    ASSOCIATION = "association"


class QualityStatus(StrEnum):
    CONFIRMED = "confirmed"
    NEEDS_REVIEW = "needs_review"
    VIOLATION = "violation"
    INSUFFICIENT_DATA = "insufficient_data"


class ApprovalStatus(StrEnum):
    NOT_REQUESTED = "not_requested"
    REQUESTED = "requested"
    APPROVED = "approved"
    REJECTED = "rejected"


class AccessMode(StrEnum):
    NOT_APPLICABLE = "not_applicable"
    READ = "read"
    WRITE = "write"
    READ_WRITE = "read_write"


@dataclass(frozen=True)
class Attribute:
    name: str
    value: str | int | float | bool | tuple[str, ...] | None


@dataclass(frozen=True)
class Provenance:
    kind: str
    author: str
    source_ids: tuple[UUID, ...] = ()
    basis: tuple[str, ...] = ()
    fragment: str | None = None


@dataclass(frozen=True)
class Quality:
    status: QualityStatus = QualityStatus.NEEDS_REVIEW
    basis: str = "Architecture checks have not run"


@dataclass(frozen=True)
class Approval:
    status: ApprovalStatus = ApprovalStatus.NOT_REQUESTED
    note: str = "Human approval has not been requested"


@dataclass(frozen=True)
class ArchitectureObject:
    id: UUID
    name: str
    kind: ObjectKind
    provenance: Provenance
    attributes: tuple[Attribute, ...] = ()
    owner_id: UUID | None = None
    storage_id: UUID | None = None
    quality: Quality = Quality()
    approval: Approval = Approval()


@dataclass(frozen=True)
class RelationshipSemantics:
    data_ids: tuple[UUID, ...] = ()
    interface_id: UUID | None = None
    interaction_id: UUID | None = None
    access_mode: AccessMode = AccessMode.NOT_APPLICABLE


@dataclass(frozen=True)
class Relationship:
    id: UUID
    name: str
    kind: RelationshipKind
    source_id: UUID
    target_id: UUID
    provenance: Provenance
    semantics: RelationshipSemantics = field(default_factory=RelationshipSemantics)
    attributes: tuple[Attribute, ...] = ()
    quality: Quality = Quality()
    approval: Approval = Approval()


@dataclass(frozen=True)
class Source:
    id: UUID
    document_id: str
    version_id: str
    sha256: str
    path: str
    section: str


@dataclass(frozen=True)
class Decision:
    id: UUID
    proposal: str
    alternative: str
    provenance: Provenance
    approval: Approval = Approval()


@dataclass(frozen=True)
class ViewFolder:
    id: UUID
    name: str
    parent_id: UUID | None = None


@dataclass(frozen=True)
class ViewNode:
    id: UUID
    object_id: UUID
    x: float = 0.0
    y: float = 0.0
    label_override: str | None = None
    style: tuple[Attribute, ...] = ()


@dataclass(frozen=True)
class ViewEdge:
    id: UUID
    relationship_id: UUID
    source_node_id: UUID
    target_node_id: UUID
    points: tuple[tuple[float, float], ...] = ()
    label_override: str | None = None
    style: tuple[Attribute, ...] = ()


@dataclass(frozen=True)
class ViewReference:
    id: UUID
    target_view_id: UUID
    x: float = 0.0
    y: float = 0.0


@dataclass(frozen=True)
class ViewGroup:
    id: UUID
    label: str
    node_ids: tuple[UUID, ...]
    object_id: UUID | None = None


@dataclass(frozen=True)
class View:
    id: UUID
    name: str
    folder_id: UUID
    viewpoint: str
    nodes: tuple[ViewNode, ...] = ()
    edges: tuple[ViewEdge, ...] = ()
    references: tuple[ViewReference, ...] = ()
    groups: tuple[ViewGroup, ...] = ()
    scale: float = 1.0


@dataclass(frozen=True)
class ArchitectureModel:
    workspace_id: UUID
    name: str
    objects: tuple[ArchitectureObject, ...] = ()
    relationships: tuple[Relationship, ...] = ()
    sources: tuple[Source, ...] = ()
    decisions: tuple[Decision, ...] = ()
    folders: tuple[ViewFolder, ...] = ()
    views: tuple[View, ...] = ()
    selected_object_ids: tuple[UUID, ...] = ()
    # Tree ordering is a sequence; catalogue collections are ID-sorted by the codec.
    tree_order: tuple[UUID, ...] = ()
