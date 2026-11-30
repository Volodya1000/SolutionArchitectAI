from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramCommand,
    DiagramView,
)


class DiagramRenderer(Protocol):
    async def render(self, puml: str, *, provenance: str = "") -> str: ...


class DiagramStore(Protocol):
    async def choices(self, task_id: UUID) -> tuple[DiagramChoice, ...]: ...
    async def replay(
        self, task_id: UUID, chat_id: UUID, command: DiagramCommand
    ) -> DiagramView | None: ...
    async def save(
        self, chat_id: UUID, command: DiagramCommand, result: DiagramView, svg: str
    ) -> DiagramView: ...
    async def get(self, task_id: UUID, message_id: UUID) -> tuple[DiagramView, str]: ...
    async def list_messages(self, task_id: UUID, chat_id: UUID) -> tuple[UUID, ...]: ...
