from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramManifest,
    DiagramSource,
)


@dataclass(frozen=True, slots=True)
class DiagramSourceIdentity:
    task_id: UUID
    source: DiagramSource
    revision_label: str
    model_digest: str


@dataclass(frozen=True, slots=True)
class DiagramArtifact:
    """Encoded file bytes; format/MIME describe their interpretation, never guessed."""

    file_format: str
    mime_type: str
    data: bytes

    @property
    def digest(self) -> str:
        return sha256(self.data).hexdigest()


@dataclass(frozen=True, slots=True)
class GeneratedDiagram:
    manifest: DiagramManifest
    source_document: DiagramArtifact
    preview: DiagramArtifact
