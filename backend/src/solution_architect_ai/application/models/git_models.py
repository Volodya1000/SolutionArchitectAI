from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from solution_architect_ai.domain.architecture.model import ArchitectureModel


@dataclass(frozen=True)
# Immutable publication recipe metadata is a flat wire record.
class CommitMetadata:  # pylint: disable=too-many-instance-attributes
    operation_id: UUID
    task_id: UUID
    draft_version: int
    expected_head: str
    payload_digest: str
    actor_id: UUID
    actor_name: str
    reason: str
    timestamp: int
    timezone: str
    serializer_version: str = "1"


@dataclass(frozen=True)
class ModelFile:
    path: str
    content: str


@dataclass(frozen=True)
class FrozenObject:
    kind: str
    oid: str
    data_hex: str


@dataclass(frozen=True)
# Recipe persists exact objects; derived values are verified again before use.
class FrozenCommit:  # pylint: disable=too-many-instance-attributes
    operation_id: UUID
    expected_head: str
    files: tuple[ModelFile, ...]
    tree_sha: str
    commit_bytes: str
    planned_sha: str
    payload_digest: str
    model_digest: str
    objects: tuple[FrozenObject, ...]
    model_bytes: str


@dataclass(frozen=True)
class Revision:
    sha: str
    tree_sha: str
    parent_shas: tuple[str, ...]
    model: ArchitectureModel
    model_digest: str
    commit_bytes: str


@dataclass(frozen=True)
class PublishRefResult:
    published: bool
    observed_head: str


@dataclass(frozen=True)
class PublicationEvidence:
    commit_present: bool
    head_sha: str
    staging_sha: str | None
    retention_sha: str | None
    published: bool
    reconciliation_required: bool
    diagnostic: str | None = None


@dataclass(frozen=True)
class FileDiff:
    path: str
    change: Literal["added", "changed", "deleted"]
    before: str | None
    after: str | None


@dataclass(frozen=True)
class EntityDiff:
    collection: str
    id: UUID
    change: Literal["added", "changed", "deleted"]
    fields: tuple[str, ...]


@dataclass(frozen=True)
class ModelDiff:
    from_sha: str
    to_sha: str
    files: tuple[FileDiff, ...]
    entities: tuple[EntityDiff, ...]
