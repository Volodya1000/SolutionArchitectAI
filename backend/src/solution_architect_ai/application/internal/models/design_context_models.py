from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin


@dataclass(frozen=True)
class DesignAlias:
    alias: str
    ref: SubjectRef
    text: str
    pins: tuple[SourcePin, ...] = ()
    roles: tuple[str, ...] = ()


@dataclass(frozen=True)
class DesignContext:
    model: ArchitectureModel
    requirement_ref: EntityRevision
    view_id: UUID
    request_text: str
    feedback: str | None
    aliases: tuple[DesignAlias, ...]
    manifest_json: str
    input_digest: str
    coverage: tuple[str, ...]
