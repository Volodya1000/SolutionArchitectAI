from typing import TYPE_CHECKING, Protocol
from uuid import UUID

if TYPE_CHECKING:
    from solution_architect_ai.application.services.architecture_analysis_service import (
        ArchitectureAnalysisService,
    )
    from solution_architect_ai.application.services.architecture_history_service import (
        ArchitectureHistoryService,
    )
    from solution_architect_ai.application.services.architecture_publication_service import (
        ArchitecturePublicationService,
    )
    from solution_architect_ai.application.services.architecture_service import ArchitectureService
    from solution_architect_ai.application.services.check_service import CheckService
    from solution_architect_ai.application.services.decision_memory_service import (
        DecisionMemoryService,
    )
    from solution_architect_ai.application.services.draft_base_service import DraftBaseService


class TaskArchitectureFactory(Protocol):
    async def for_task(self, task_id: UUID, *, write: bool = False) -> "ArchitectureService": ...


class TaskArchitecturePublicationFactory(Protocol):
    async def publication_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> "ArchitecturePublicationService": ...
    async def history_for_task(self, task_id: UUID) -> "ArchitectureHistoryService": ...
    async def base_for_task(self, task_id: UUID, *, write: bool = False) -> "DraftBaseService": ...


class TaskArchitectureAnalysisFactory(Protocol):
    async def analysis_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> "ArchitectureAnalysisService": ...


class TaskDecisionMemoryFactory(Protocol):
    async def memory_for_task(self, task_id: UUID) -> "DecisionMemoryService": ...


class TaskCheckFactory(Protocol):
    async def checks_for_task(self, task_id: UUID, *, write: bool = False) -> "CheckService": ...
