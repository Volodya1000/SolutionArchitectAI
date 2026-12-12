from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


async def lookup_publication(
    context: StoreContext[ArchitecturePublicationStore],
    workspace_id: UUID,
    operation_id: UUID,
    digest: str,
) -> ArchitectureOperation | None:
    store: ArchitecturePublicationStore
    async with context.open() as store:
        await store.publication.lock_task(workspace_id)
        operation: ArchitectureOperation | None = await store.publication.find_operation(
            workspace_id, operation_id
        )
        if operation is not None and operation.intent.request_digest != digest:
            raise ArchitectureFailure(
                "operation_payload_conflict", "Operation payload, scope or actor changed"
            )
        return operation


async def save_publication(
    context: StoreContext[ArchitecturePublicationStore],
    workspace_id: UUID,
    operation: ArchitectureOperation,
) -> None:
    store: ArchitecturePublicationStore
    async with context.open() as store:
        await store.publication.lock_task(workspace_id)
        await store.publication.save_operation(operation)
