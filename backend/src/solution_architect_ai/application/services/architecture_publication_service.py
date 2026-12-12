from functools import partial
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.publication.publication_executor import (
    PublicationExecutor,
)
from solution_architect_ai.application.internal.architecture.publication.publication_journal import (
    lookup_publication,
)
from solution_architect_ai.application.internal.architecture.publication.publication_mapping import (
    operation_view,
    replay_result,
)
from solution_architect_ai.application.internal.architecture.publication.publication_preparer import (
    PublicationPreparer,
)
from solution_architect_ai.application.internal.architecture.publication.publication_recovery import (
    recover_publication,
)
from solution_architect_ai.application.internal.architecture.publication.publication_review import (
    publication_command_json,
    publication_review,
)
from solution_architect_ai.application.internal.architecture.publication.workspace_initializer import (
    WorkspaceInitializer,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.serialization import request_digest
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    OperationView,
    PublicationResult,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class ArchitecturePublicationService:
    def __init__(
        self,
        context: StoreContext[ArchitecturePublicationStore],
        codec: ArchitectureCodec,
        actor: ActorContext,
        binding: TaskBinding,
        runtime: PublicationRuntime,
    ) -> None:
        self.context: StoreContext[ArchitecturePublicationStore] = context
        self.codec: ArchitectureCodec = codec
        self.actor: ActorContext = actor
        self.binding: TaskBinding = binding
        self.runtime: PublicationRuntime = runtime
        self.scope: RepositoryScope = RepositoryScope(binding.workspace_id, binding.repository_id)

    @property
    def _task(self) -> ArchitectureTaskContext[ArchitecturePublicationStore]:
        return ArchitectureTaskContext(self.binding, self.actor, self.context)

    def _executor(self) -> PublicationExecutor:
        task: ArchitectureTaskContext[ArchitecturePublicationStore] = self._task
        return PublicationExecutor(
            task, self.runtime, PublicationPreparer(task, self.codec, self.runtime)
        )

    def authorize(self, task_id: UUID, *, write: bool = False) -> None:
        if task_id != self.actor.task_id:
            raise Missing("task")
        if write and not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")

    async def provision_workspace(self, seed: ArchitectureModel | None = None) -> str:
        self.authorize(self.binding.task_id, write=True)
        return await WorkspaceInitializer(self._task, self.runtime).provision_workspace(seed)

    async def initialize(
        self, operation_id: UUID, creation: CreateTask | None = None
    ) -> TaskBinding:
        self.authorize(self.binding.task_id, write=True)
        result: TaskBinding = await self.runtime.runner.run(
            partial(
                WorkspaceInitializer(self._task, self.runtime).initialize_owned,
                operation_id,
                creation,
            )
        )
        self.binding = result
        return result

    async def publish(self, task_id: UUID, command: PublishDraft) -> PublicationResult:
        self.authorize(task_id, write=True)
        return await self.runtime.runner.run(partial(self._publish_owned, command))

    async def review(self, task_id: UUID, version: int, head: str) -> DraftPublicationReview:
        self.authorize(task_id)
        async with self.runtime.lock.acquire(self.scope.repository_id):
            observed: str = await self.runtime.repository.read_head(
                self.scope, self.binding.branch_ref or ""
            )
            store: ArchitecturePublicationStore
            async with self.context.open() as store:
                binding: TaskBinding = await store.publication.lock_task(self.scope.workspace_id)
                if binding.git_state != TaskGitState.READY:
                    raise ArchitectureFailure("reconciliation_required", "Task branch is not ready")
                if binding.head_sha != observed or head != observed:
                    raise ArchitectureFailure("git_head_conflict", "Review the current task HEAD")
                current: DraftRevision | None = await store.current(task_id)
                if current is None:
                    raise Missing("architecture_draft")
                selected: DraftRevision = await store.revision(task_id, version)
                return await publication_review(
                    binding, current, selected, self.runtime.repository, self.codec
                )

    async def _publish_owned(self, command: PublishDraft) -> PublicationResult:
        async with self.runtime.lock.acquire(self.scope.repository_id):
            digest: str = request_digest(
                self.actor,
                self.binding,
                CommandKind.PUBLISH_DRAFT,
                publication_command_json(command),
            )
            operation: ArchitectureOperation | None = await lookup_publication(
                self.context, self.scope.workspace_id, command.operation_id, digest
            )
            if operation is None:
                operation = await PublicationPreparer(self._task, self.codec, self.runtime).prepare(
                    command, digest
                )
                await self.runtime.events.reached("after_sql_prepared", command.operation_id)
            operation = await self._executor().resume(operation)
            result: PublicationResult | TaskBinding = replay_result(operation)
            if not isinstance(result, PublicationResult):
                raise ArchitectureFailure(
                    "operation_payload_conflict", "Expected publication result"
                )
            await self.runtime.events.reached("before_http_response", command.operation_id)
            return result

    async def get_operation(self, operation_id: UUID) -> OperationView:
        store: ArchitecturePublicationStore
        async with self.context.open() as store:
            operation: ArchitectureOperation | None = await store.publication.find_operation(
                self.scope.workspace_id, operation_id
            )
        if operation is None:
            raise Missing("architecture_operation")
        return operation_view(operation)

    async def recover_operation(self, operation_id: UUID) -> OperationView:
        task: ArchitectureTaskContext[ArchitecturePublicationStore] = self._task
        return await recover_publication(
            task,
            self.runtime,
            WorkspaceInitializer(task, self.runtime),
            self._executor(),
            operation_id,
        )
