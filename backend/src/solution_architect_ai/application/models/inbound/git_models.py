from dataclasses import dataclass
from typing import Literal
from uuid import UUID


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
