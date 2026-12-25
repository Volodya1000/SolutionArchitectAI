from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.outbound.requirement_briefs import BriefSelection


class RequirementBriefStore(Protocol):
    async def requirements(self, run_id: UUID, *, lock: bool) -> list[RequirementView]: ...

    async def choices(self, run_id: UUID) -> dict[UUID, BriefSelection]: ...

    async def save(self, run_id: UUID, selection: BriefSelection) -> None: ...
