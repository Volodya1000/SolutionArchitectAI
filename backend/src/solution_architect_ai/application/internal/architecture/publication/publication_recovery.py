from dataclasses import replace
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.publication.publication_executor import (
    PublicationExecutor,
)
from solution_architect_ai.application.internal.architecture.publication.publication_journal import (
    save_publication,
)
from solution_architect_ai.application.internal.architecture.publication.publication_mapping import (
    operation_view,
)
from solution_architect_ai.application.internal.architecture.publication.workspace_initializer import (
    WorkspaceInitializer,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationStage,
    OperationView,
    RecoveryStatus,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)


async def recover_publication(
    task: ArchitectureTaskContext[ArchitecturePublicationStore],
    runtime: PublicationRuntime,
    initializer: WorkspaceInitializer,
    executor: PublicationExecutor,
    operation_id: UUID,
) -> OperationView:
    async with runtime.lock.acquire(task.scope.repository_id):
        store: ArchitecturePublicationStore
        async with task.store_context.open() as store:
            await store.publication.lock_task(task.scope.workspace_id)
            operation: ArchitectureOperation | None = await store.publication.find_operation(
                task.scope.workspace_id, operation_id
            )
        if operation is None:
            raise Missing("architecture_operation")
        if operation.stage == OperationStage.COMPLETED:
            await executor.cleanup_completed(operation)
        else:
            try:
                operation = await (
                    initializer.resume_initialization(operation)
                    if operation.intent.command_kind == CommandKind.CREATE_TASK_BRANCH
                    else executor.resume(operation)
                )
            except ArchitectureFailure as error:
                operation = replace(
                    operation,
                    recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED,
                    diagnostic=str(error),
                )
                await save_publication(task.store_context, task.scope.workspace_id, operation)
        return operation_view(operation)
