import logging
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import ChatError
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationView,
    RecoveryStatus,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.protocols.outbound.architecture_recovery_protocols import (
    RecoveryFactory,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)


class ArchitectureRecovery:
    def __init__(self, factory: RecoveryFactory, workspace: WorkspacePublicationService) -> None:
        self.factory: RecoveryFactory = factory
        self.workspace: WorkspacePublicationService = workspace

    async def recover_pending(self, repository_id: UUID | None = None) -> tuple[OperationView, ...]:
        results: list[OperationView] = []
        try:
            pending: tuple[ArchitectureOperation, ...] = await self.workspace.pending_publications()
        except ChatError as error:
            logging.getLogger(__name__).warning(
                "publication_recovery_pending error=%s", type(error).__name__
            )
            return ()
        operation: ArchitectureOperation
        for operation in pending:
            if not should_recover(operation, repository_id):
                continue
            try:
                service: ArchitecturePublicationService = await self.factory.service_for_recovery(
                    operation
                )
                results.append(await service.recover_operation(operation.intent.operation_id))
            except (ChatError, OSError, TimeoutError) as error:
                logging.getLogger(__name__).warning(
                    "publication_recovery_pending operation=%s error=%s",
                    operation.intent.operation_id,
                    type(error).__name__,
                )
        return tuple(results)


def should_recover(operation: ArchitectureOperation, repository_id: UUID | None) -> bool:
    return operation.recovery_status != RecoveryStatus.RECONCILIATION_REQUIRED and (
        repository_id is None or operation.intent.binding.repository_id == repository_id
    )
