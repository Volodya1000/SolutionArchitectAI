from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.application.errors.clarification_errors import PermissionDenied


@dataclass(frozen=True)
class ActorContext:
    id: UUID
    name: str
    task_id: UUID
    can_write: bool = True
    workspace_id: UUID | None = None

    @classmethod
    def local(cls, task_id: UUID) -> ActorContext:
        return cls(
            UUID("10000000-0000-4000-8000-000000000003"),
            "Локальный архитектор",
            task_id,
            workspace_id=UUID("10000000-0000-4000-8000-000000000004"),
        )


def ensure_can_write(actor: ActorContext) -> None:
    if not actor.can_write:
        raise PermissionDenied("architecture_write_denied")
