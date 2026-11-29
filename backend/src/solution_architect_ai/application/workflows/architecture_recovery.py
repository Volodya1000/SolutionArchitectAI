import asyncio
import logging
from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import ChatError
from solution_architect_ai.application.models.publication_models import (
    ArchitectureOperation,
    OperationView,
    RecoveryStatus,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)


class RecoveryFactory(Protocol):
    async def pending_publications(self) -> tuple[ArchitectureOperation, ...]: ...
    async def service_for_recovery(
        self, operation: ArchitectureOperation
    ) -> ArchitecturePublicationService: ...


class ArchitectureRecovery:
    def __init__(self, factory: RecoveryFactory) -> None:
        self.factory: RecoveryFactory = factory
        self.stopping: asyncio.Event = asyncio.Event()

    async def recover_pending(self, repository_id: UUID | None = None) -> tuple[OperationView, ...]:
        results: list[OperationView] = []
        try:
            pending: tuple[ArchitectureOperation, ...] = await self.factory.pending_publications()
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

    async def serve(self) -> None:
        while not self.stopping.is_set():
            try:
                await asyncio.wait_for(self.stopping.wait(), 5)
            except TimeoutError:
                await self.recover_pending()


def should_recover(operation: ArchitectureOperation, repository_id: UUID | None) -> bool:
    return operation.recovery_status != RecoveryStatus.RECONCILIATION_REQUIRED and (
        repository_id is None or operation.intent.binding.repository_id == repository_id
    )
