from typing import Literal, Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramCommand,
    DiagramView,
)
from solution_architect_ai.application.models.outbound.diagram_models import (
    DiagramArtifact,
    DiagramSourceIdentity,
    GeneratedDiagram,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class DiagramGenerator(Protocol):
    async def generate(
        self,
        model: ArchitectureModel,
        view_id: UUID,
        source_identity: DiagramSourceIdentity,
        profile: Literal["light-v1"],
    ) -> GeneratedDiagram: ...


class DiagramRenderer(Protocol):
    """PlantUML transport returning raw SVG bytes; sanitization belongs to generation."""

    async def render(self, puml: str) -> bytes: ...


class DiagramStore(Protocol):
    async def choices(self, task_id: UUID) -> tuple[DiagramChoice, ...]: ...
    async def replay(
        self, task_id: UUID, chat_id: UUID, command: DiagramCommand
    ) -> DiagramView | None: ...
    async def save(
        self,
        chat_id: UUID,
        command: DiagramCommand,
        message_id: UUID,
        source_identity: DiagramSourceIdentity,
        generated: GeneratedDiagram,
    ) -> DiagramView: ...
    async def get(self, task_id: UUID, message_id: UUID) -> tuple[DiagramView, DiagramArtifact]: ...
    async def list_messages(self, task_id: UUID, chat_id: UUID) -> tuple[UUID, ...]: ...
