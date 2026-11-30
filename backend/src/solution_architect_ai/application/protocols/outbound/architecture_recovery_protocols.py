from typing import TYPE_CHECKING, Protocol

from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)

if TYPE_CHECKING:
    from solution_architect_ai.application.services.architecture_publication_service import (
        ArchitecturePublicationService,
    )


class RecoveryFactory(Protocol):
    async def pending_publications(self) -> tuple[ArchitectureOperation, ...]: ...
    async def service_for_recovery(
        self, operation: ArchitectureOperation
    ) -> "ArchitecturePublicationService": ...
