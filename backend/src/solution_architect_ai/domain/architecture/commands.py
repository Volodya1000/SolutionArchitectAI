from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    Relationship,
    View,
    ViewFolder,
)


@dataclass(frozen=True)
class RenameObject:
    object_id: UUID
    name: str


@dataclass(frozen=True)
class MoveViewNode:
    view_id: UUID
    node_id: UUID
    x: float
    y: float


@dataclass(frozen=True)
class PutObject:
    architecture_object: ArchitectureObject


@dataclass(frozen=True)
class PutRelationship:
    relationship: Relationship


@dataclass(frozen=True)
class SetRelationshipTarget:
    relationship_id: UUID
    target_id: UUID


@dataclass(frozen=True)
class PutView:
    view: View


@dataclass(frozen=True)
class PutFolder:
    folder: ViewFolder


@dataclass(frozen=True)
class RemoveObject:
    object_id: UUID


@dataclass(frozen=True)
class RemoveView:
    view_id: UUID


type ArchitectureCommand = (
    RenameObject
    | MoveViewNode
    | PutObject
    | PutRelationship
    | SetRelationshipTarget
    | PutView
    | PutFolder
    | RemoveObject
    | RemoveView
)
