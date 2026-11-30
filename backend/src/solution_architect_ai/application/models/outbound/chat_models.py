from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.domain.runs import RunStatus


class PendingRun(DTO):
    id: UUID
    status: RunStatus
    created_at: datetime


@dataclass(frozen=True)
class Chunk:
    text: str = ""
    finish: str | None = None
