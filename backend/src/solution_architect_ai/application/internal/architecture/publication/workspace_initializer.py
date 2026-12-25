from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.publication.provisioning import (
    provision_repository,
)
from solution_architect_ai.application.internal.architecture.publication.publication_journal import (
    lookup_publication,
)
from solution_architect_ai.application.internal.architecture.publication.publication_mapping import (
    replay_result,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.serialization import request_digest
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    InitializeArchitecture,
    OperationStage,
    PublicationResult,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    TaskArchitectureStatus,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class WorkspaceInitializer:
    def __init__(
        self,
        task: ArchitectureTaskContext[ArchitecturePublicationStore],
        runtime: PublicationRuntime,
    ) -> None:
        self.task: ArchitectureTaskContext[ArchitecturePublicationStore] = task
        self.runtime: PublicationRuntime = runtime

    async def provision_workspace(self, seed: ArchitectureModel | None = None) -> str:
        return await provision_repository(
            self.task.store_context, self.runtime, self.task.scope, seed
        )

    async def initialize_owned(
        self, operation_id: UUID, creation: CreateTask | None
    ) -> TaskBinding:
        async with self.runtime.lock.acquire(self.task.scope.repository_id):
            command: InitializeArchitecture | CreateTask = creation or InitializeArchitecture(
                operation_id=operation_id
            )
            digest: str = request_digest(
                self.task.actor,
                self.task.binding,
                CommandKind.CREATE_TASK_BRANCH,
                command.model_dump_json(),
            )
            operation: ArchitectureOperation | None = await lookup_publication(
                self.task.store_context, self.task.scope.workspace_id, operation_id, digest
            )
            if operation is None:
                base: str = await self.runtime.repository.read_head(
                    self.task.scope, "refs/heads/main"
                )
                store: ArchitecturePublicationStore
                async with self.task.store_context.open() as store:
                    binding: TaskBinding = await store.publication.lock_task(
                        self.task.scope.workspace_id
                    )
                    if binding.git_state not in (
                        TaskGitState.UNINITIALIZED,
                        TaskGitState.INITIALIZING,
                    ):
                        raise ArchitectureFailure(
                            "task_already_initialized", "Task already has a Git branch"
                        )
                    if binding.branch_ref is None:
                        status: TaskArchitectureStatus = (
                            await store.publication.architecture_status(
                                self.task.scope.workspace_id
                            )
                        )
                        if status.planned_branch_ref is None:
                            raise ArchitectureFailure(
                                "invalid_git_ref", "A new task requires a server task ref"
                            )
                        binding = replace(binding, branch_ref=status.planned_branch_ref)
                    operation = await store.publication.prepare_operation(
                        PublicationIntent(
                            operation_id,
                            CommandKind.CREATE_TASK_BRANCH,
                            binding,
                            self.task.actor,
                            digest,
                            digest,
                            datetime.now(UTC),
                            None,
                            base,
                            None,
                            command.model_dump_json(),
                        )
                    )
                await self.runtime.events.reached("after_sql_prepared", operation_id)
            if operation.stage != OperationStage.COMPLETED:
                operation = await self.resume_initialization(operation)
            result: PublicationResult | TaskBinding = replay_result(operation)
            if not isinstance(result, TaskBinding):
                raise ArchitectureFailure(
                    "operation_payload_conflict", "Expected task initialization result"
                )
            return result

    async def resume_initialization(
        self, operation: ArchitectureOperation
    ) -> ArchitectureOperation:
        intent: PublicationIntent = operation.intent
        base: str = await self.runtime.repository.create_task_branch(
            self.task.scope,
            intent.binding.branch_ref or "",
            intent.expected_head,
            intent.operation_id,
        )
        await self.runtime.events.reached("after_ref_cas", intent.operation_id)
        observed: str = await self.runtime.repository.read_head(
            self.task.scope, intent.binding.branch_ref or ""
        )
        binding: TaskBinding = replace(
            intent.binding, base_main_sha=base, head_sha=base, git_state=TaskGitState.READY
        )
        operation = operation.succeed(
            binding,
            recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED
            if observed != base
            else RecoveryStatus.READY,
            diagnostic="External branch advance during initialization"
            if observed != base
            else None,
        )
        store: ArchitecturePublicationStore
        async with self.task.store_context.open() as store:
            await store.publication.lock_task(self.task.scope.workspace_id)
            await store.publication.complete_operation(operation, observed)
            await self.runtime.events.reached("before_result_sql_commit", intent.operation_id)
        return operation
