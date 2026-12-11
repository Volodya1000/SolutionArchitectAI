from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)


def request_digest(
    actor: ActorContext, binding: TaskBinding, kind: CommandKind, command_json: str
) -> str:
    return sha256(
        f"architecture-command-v1/{actor.id}/{binding.workspace_id}/{binding.task_id}/{binding.repository_id}/{kind}\n{command_json}".encode()
    ).hexdigest()


async def lookup_publication(
    context: StoreContext[ArchitectureStore], workspace_id: UUID, operation_id: UUID, digest: str
) -> ArchitectureOperation | None:
    store: ArchitectureStore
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
    context: StoreContext[ArchitectureStore], workspace_id: UUID, operation: ArchitectureOperation
) -> None:
    store: ArchitectureStore
    async with context.open() as store:
        await store.publication.lock_task(workspace_id)
        await store.publication.save_operation(operation)
