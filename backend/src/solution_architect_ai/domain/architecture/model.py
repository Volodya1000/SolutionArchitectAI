from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.checks import CheckReport, CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    Approval,
    ApprovalStatus,
    EntityRevision,
    Provenance,
    Quality,
    QualityStatus,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)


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
class ArchitectureObject:
    id: UUID
    name: str
    kind: ObjectKind
    provenance: Provenance
    attributes: tuple[Attribute, ...] = ()
    owner_id: UUID | None = None
    storage_id: UUID | None = None
    platform_id: UUID | None = None
    quality: Quality = field(default_factory=Quality)
    approval: Approval = field(default_factory=Approval)
    alias: str | None = None
    revision: int = 1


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
    quality: Quality = field(default_factory=Quality)
    approval: Approval = field(default_factory=Approval)
    alias: str | None = None
    revision: int = 1


@dataclass(frozen=True)
class Source:
    id: UUID
    document_id: str
    version_id: str
    sha256: str
    path: str
    section: str


class DecisionStatus(StrEnum):
    PROPOSED = "proposed"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


@dataclass(frozen=True)
class Decision:
    id: UUID
    proposal: str
    alternative: str
    provenance: Provenance
    approval: Approval = field(default_factory=Approval)
    status: DecisionStatus = DecisionStatus.PROPOSED
    revision: int = 1
    requirement_refs: tuple[EntityRevision, ...] = ()
    rule_refs: tuple[EntityRevision, ...] = ()
    subject_refs: tuple[SubjectRef, ...] = ()
    freshness: Freshness = Freshness.STALE
    migration_note: str | None = None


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
    notation_type: str | None = None
    renderer_alias: str | None = None
    label_template: str | None = None
    wrap_label: bool = False


@dataclass(frozen=True)
class ViewEdge:
    id: UUID
    relationship_id: UUID
    source_node_id: UUID
    target_node_id: UUID
    points: tuple[tuple[float, float], ...] = ()
    label_override: str | None = None
    style: tuple[Attribute, ...] = ()
    notation_type: str | None = None
    access_mode: AccessMode = AccessMode.NOT_APPLICABLE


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
class RendererProfile:
    engine: str | None = None
    layout: str | None = None
    direction: str | None = None
    canvas: str | None = None
    source: str | None = None
    image: str | None = None
    scale: float = 1.0


@dataclass(frozen=True)
class TaskArchitectureScope:
    task_id: UUID
    name: str
    context: tuple[Attribute, ...] = ()
    selected_object_ids: tuple[UUID, ...] = ()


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
    renderer: RendererProfile = field(default_factory=RendererProfile)


@dataclass(frozen=True)
# Frozen domain/wire record preserves the approved flat contract.
class ArchitectureModel:  # pylint: disable=too-many-instance-attributes
    workspace_id: UUID
    name: str
    objects: tuple[ArchitectureObject, ...] = ()
    relationships: tuple[Relationship, ...] = ()
    sources: tuple[SourcePin | Source, ...] = ()
    decisions: tuple[Decision, ...] = ()
    folders: tuple[ViewFolder, ...] = ()
    views: tuple[View, ...] = ()
    selected_object_ids: tuple[UUID, ...] = ()
    # Tree ordering is a sequence; catalogue collections are ID-sorted by the codec.
    tree_order: tuple[UUID, ...] = ()

    requirements: tuple[Requirement, ...] = ()
    rules: tuple[ArchitectureRule, ...] = ()
    checks: tuple[CheckResult, ...] = ()
    check_report: CheckReport = field(default_factory=CheckReport)
    scope: TaskArchitectureScope | None = None
    analysis: AnalysisSnapshot | None = None


__all__ = (
    "AccessMode",
    "AnalysisSnapshot",
    "Approval",
    "ApprovalStatus",
    "ArchitectureModel",
    "ArchitectureObject",
    "ArchitectureRule",
    "Attribute",
    "CheckReport",
    "CheckResult",
    "Decision",
    "DecisionStatus",
    "EntityRevision",
    "Freshness",
    "ObjectKind",
    "Provenance",
    "Quality",
    "QualityStatus",
    "Relationship",
    "RelationshipKind",
    "RelationshipSemantics",
    "RendererProfile",
    "Requirement",
    "Source",
    "SourcePin",
    "SubjectKind",
    "SubjectRef",
    "TaskArchitectureScope",
    "View",
    "ViewEdge",
    "ViewFolder",
    "ViewGroup",
    "ViewNode",
    "ViewReference",
)
