from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.models.inbound.diagram_models import DiagramSource
from solution_architect_ai.domain.architecture.model import ArchitectureModel


@dataclass(frozen=True)
class DocumentSketchSource:
    version_id: UUID


@dataclass(frozen=True)
class SketchGenerationContext:
    task_id: UUID
    source: DiagramSource | DocumentSketchSource
    revision_label: str
    model_digest: str
    model: ArchitectureModel
    source_fragments: tuple[ContextFragment, ...] = ()


@dataclass(frozen=True)
class GeneratedSketch:
    puml: str
    svg: bytes
