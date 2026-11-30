from dataclasses import replace
from datetime import UTC, datetime
from functools import partial
from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.publication_candidate import (
    selected_model,
    verified_candidate,
)
from solution_architect_ai.application.internal.architecture.publication_identity import (
    request_digest,
)
from solution_architect_ai.application.internal.architecture.publication_mapping import (
    operation_view,
)
from solution_architect_ai.application.internal.architecture.publication_runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.models.inbound.publication_models import (
    InitializeArchitecture,
    OperationFailure,
    OperationOutcome,
    OperationStage,
    OperationView,
    PublicationResult,
    PublishDraft,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import (
    CreateTask,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    PublicationEvidence,
    PublishRefResult,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureRepository,
    ArchitectureStore,
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.protocols.outbound.publication_runner_protocols import (
    PublicationCommandRunner,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin


def replay_result(operation: ArchitectureOperation) -> PublicationResult | TaskBinding:
    if operation.error is not None:
        raise ArchitectureFailure(
            operation.error.code, operation.error.message, status_code=operation.error.status_code
        )
    if isinstance(operation.result, (PublicationResult, TaskBinding)):
        return operation.result
    raise ArchitectureFailure("publication_pending", "Operation is pending recovery")


class ArchitecturePublicationService:
    def __init__(
        self,
        context: StoreContext[ArchitectureStore],
        codec: ArchitectureCodec,
        actor: ActorContext,
        binding: TaskBinding,
        runtime: PublicationRuntime,
    ) -> None:
        self.context: StoreContext[ArchitectureStore] = context
        self.codec: ArchitectureCodec = codec
        self.actor: ActorContext = actor
        self.binding: TaskBinding = binding
        self.scope: RepositoryScope = RepositoryScope(binding.workspace_id, binding.repository_id)
        self.repository: ArchitectureRepository = runtime.repository
        self.lock: RepositoryLock = runtime.lock
        self.sources: SourcePinService = runtime.sources
        self.events: PublicationObserver = runtime.events
        self.runner: PublicationCommandRunner = runtime.runner

    def authorize(self, task_id: UUID, *, write: bool = False) -> None:
        if task_id != self.actor.task_id:
            raise Missing("task")
        if write and not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")

    async def provision_workspace(self, seed: ArchitectureModel | None = None) -> str:
        self.authorize(self.binding.task_id, write=True)
        store: ArchitectureStore
        async with self.context.open() as store:
            ready: bool = await store.publication.repository_is_ready(self.scope.workspace_id)
        head: str = (
            await self.repository.read_head(self.scope, "refs/heads/main")
            if ready
            else await self.repository.provision(
                self.scope,
                seed or ArchitectureModel(self.scope.workspace_id, "Workspace architecture"),
            )
        )
        async with self.context.open() as store:
            await store.publication.lock_task(self.scope.workspace_id)
            await store.publication.mark_repository_ready(self.scope.workspace_id)
        return head

    async def initialize(
        self, operation_id: UUID, creation: CreateTask | None = None
    ) -> TaskBinding:
        self.authorize(self.binding.task_id, write=True)
        result: TaskBinding = await self.runner.run(
            partial(self.initialize_owned, operation_id, creation)
        )
        self.binding = result
        return result

    async def initialize_owned(
        self, operation_id: UUID, creation: CreateTask | None
    ) -> TaskBinding:
        async with self.lock.acquire(self.scope.repository_id):
            command: InitializeArchitecture | CreateTask = creation or InitializeArchitecture(
                operation_id=operation_id
            )
            digest: str = request_digest(
                self.actor, self.binding, CommandKind.CREATE_TASK_BRANCH, command.model_dump_json()
            )
            operation: ArchitectureOperation | None = await self.lookup(operation_id, digest)
            if operation is None:
                base: str = await self.repository.read_head(self.scope, "refs/heads/main")
                store: ArchitectureStore
                async with self.context.open() as store:
                    binding: TaskBinding = await store.publication.lock_task(
                        self.scope.workspace_id
                    )
                    if binding.git_state not in (
                        TaskGitState.UNINITIALIZED,
                        TaskGitState.INITIALIZING,
                    ):
                        raise ArchitectureFailure(
                            "task_already_initialized", "Task already has a Git branch"
                        )
                    binding = replace(binding, branch_ref=f"refs/heads/task/{binding.task_id}")
                    operation = await store.publication.prepare_operation(
                        PublicationIntent(
                            operation_id,
                            CommandKind.CREATE_TASK_BRANCH,
                            binding,
                            self.actor,
                            digest,
                            digest,
                            datetime.now(UTC),
                            None,
                            base,
                            None,
                            command.model_dump_json(),
                        )
                    )
                await self.events.reached("after_sql_prepared", operation_id)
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
        base: str = await self.repository.create_task_branch(
            self.scope, intent.binding.branch_ref or "", intent.expected_head, intent.operation_id
        )
        await self.events.reached("after_ref_cas", intent.operation_id)
        observed: str = await self.repository.read_head(self.scope, intent.binding.branch_ref or "")
        binding: TaskBinding = replace(
            intent.binding, base_main_sha=base, head_sha=base, git_state=TaskGitState.READY
        )
        operation = replace(
            operation,
            stage=OperationStage.COMPLETED,
            outcome=OperationOutcome.SUCCEEDED,
            inputs_ready=True,
            result=binding,
            recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED
            if observed != base
            else RecoveryStatus.READY,
            diagnostic="External branch advance during initialization"
            if observed != base
            else None,
        )
        store: ArchitectureStore
        async with self.context.open() as store:
            await store.publication.lock_task(self.scope.workspace_id)
            await store.publication.complete_operation(operation, observed)
            await self.events.reached("before_result_sql_commit", intent.operation_id)
        return operation

    async def publish(self, task_id: UUID, command: PublishDraft) -> PublicationResult:
        self.authorize(task_id, write=True)
        return await self.runner.run(partial(self.publish_owned, command))

    async def publish_owned(self, command: PublishDraft) -> PublicationResult:
        async with self.lock.acquire(self.scope.repository_id):
            digest: str = request_digest(
                self.actor, self.binding, CommandKind.PUBLISH_DRAFT, command.model_dump_json()
            )
            operation: ArchitectureOperation | None = await self.lookup(
                command.operation_id, digest
            )
            if operation is None:
                operation = await self.prepare(command, digest)
                await self.events.reached("after_sql_prepared", command.operation_id)
            operation = await self.resume(operation)
            result: PublicationResult | TaskBinding = replay_result(operation)
            if not isinstance(result, PublicationResult):
                raise ArchitectureFailure(
                    "operation_payload_conflict", "Expected publication result"
                )
            await self.events.reached("before_http_response", command.operation_id)
            return result

    async def lookup(self, operation_id: UUID, digest: str) -> ArchitectureOperation | None:
        store: ArchitectureStore
        async with self.context.open() as store:
            await store.publication.lock_task(self.scope.workspace_id)
            operation: ArchitectureOperation | None = await store.publication.find_operation(
                self.scope.workspace_id, operation_id
            )
            if operation is not None and operation.intent.request_digest != digest:
                raise ArchitectureFailure(
                    "operation_payload_conflict", "Operation payload, scope or actor changed"
                )
            return operation

    async def prepare(self, command: PublishDraft, digest: str) -> ArchitectureOperation:
        observed: str = await self.repository.read_head(self.scope, self.binding.branch_ref or "")
        store: ArchitectureStore
        async with self.context.open() as store:
            binding: TaskBinding = await store.publication.lock_task(self.scope.workspace_id)
            if binding.git_state != TaskGitState.READY:
                raise ArchitectureFailure("reconciliation_required", "Task branch is not ready")
            current: DraftRevision | None = await store.current(binding.task_id, lock=True)
            if current is None or current.version != command.draft_version:
                raise ArchitectureFailure(
                    "draft_version_conflict", "Select the current draft before publication"
                )
            if observed != command.expected_head or binding.head_sha != observed:
                raise ArchitectureFailure(
                    "git_head_conflict", "Task HEAD changed; review its new base"
                )
            if current.base_head != observed:
                raise ArchitectureFailure(
                    "draft_base_conflict", "Review and accept the current branch base first"
                )
            selected: str = sha256(
                (current.canonical_json or current.raw_json).encode()
            ).hexdigest()
            intent: PublicationIntent = PublicationIntent(
                command.operation_id,
                CommandKind.PUBLISH_DRAFT,
                binding,
                self.actor,
                digest,
                sha256(f"{digest}/{selected}".encode()).hexdigest(),
                datetime.now(UTC),
                current.version,
                observed,
                selected,
                command.model_dump_json(),
            )
            operation: ArchitectureOperation = await store.publication.prepare_operation(intent)
            await self.reserve_candidate_sources(store, current, command.operation_id)
            return operation

    async def reserve_candidate_sources(
        self, store: ArchitectureStore, revision: DraftRevision, operation_id: UUID
    ) -> None:
        model: ArchitectureModel | None = self.codec.decode(
            revision.canonical_json or revision.raw_json
        ).model
        if model is not None:
            await store.reserve_sources(
                operation_id,
                tuple(pin.version_id for pin in model.sources if isinstance(pin, SourcePin)),
            )

    async def freeze(self, operation: ArchitectureOperation) -> ArchitectureOperation:
        intent: PublicationIntent = operation.intent
        store: ArchitectureStore
        async with self.context.open() as store:
            revision: DraftRevision = await store.revision(
                intent.binding.task_id, intent.draft_version or 0
            )
            if (
                sha256((revision.canonical_json or revision.raw_json).encode()).hexdigest()
                != intent.selected_draft_digest
            ):
                raise ArchitectureFailure(
                    "draft_digest_mismatch", "Selected immutable draft changed"
                )
            model: ArchitectureModel = selected_model(self.codec, revision, intent)
            if await store.validate_registered_revisions(self.scope.workspace_id, model):
                raise ArchitectureFailure(
                    "architecture_model_invalid", "Registered revisions do not match"
                )
        candidate: ArchitectureModel = await verified_candidate(model, intent, self.sources)
        command: PublishDraft = PublishDraft.model_validate_json(intent.command_json)
        frozen: FrozenCommit = self.repository.plan_commit(
            self.scope,
            candidate,
            CommitMetadata(
                intent.operation_id,
                intent.binding.task_id,
                intent.draft_version or 0,
                intent.expected_head,
                intent.payload_digest,
                intent.actor.id,
                intent.actor.name,
                command.reason,
                int(intent.created_at.timestamp()),
                "+0000",
            ),
        )
        operation = replace(operation, inputs_ready=True, frozen=frozen)
        await self.save(operation)
        await self.events.reached("after_recipe_freeze", intent.operation_id)
        return operation

    async def save(self, operation: ArchitectureOperation) -> None:
        store: ArchitectureStore
        async with self.context.open() as store:
            await store.publication.lock_task(self.scope.workspace_id)
            await store.publication.save_operation(operation)

    async def reject(
        self, operation: ArchitectureOperation, error: ArchitectureFailure
    ) -> ArchitectureOperation:
        operation = replace(
            operation,
            stage=OperationStage.COMPLETED,
            outcome=OperationOutcome.CONFLICT
            if error.code == "git_head_conflict"
            else OperationOutcome.REJECTED,
            error=OperationFailure(
                operation_id=operation.intent.operation_id,
                status_code=409 if error.code == "git_head_conflict" else 422,
                code=error.code,
                message=str(error),
            ),
        )
        store: ArchitectureStore
        async with self.context.open() as store:
            await store.publication.lock_task(self.scope.workspace_id)
            await store.publication.save_operation(operation)
            await store.publication.release_sources(
                self.scope.workspace_id, operation.intent.operation_id
            )
        return operation

    async def resume(self, operation: ArchitectureOperation) -> ArchitectureOperation:
        if operation.stage == OperationStage.COMPLETED:
            return operation
        if not operation.inputs_ready:
            try:
                operation = await self.freeze(operation)
            except ArchitectureFailure as error:
                return await self.reject(operation, error)
        frozen: FrozenCommit | None = operation.frozen
        if frozen is None:
            raise ArchitectureFailure("operation_corrupt", "Publication recipe is absent")
        return await self.resume_frozen(operation, frozen)

    async def resume_frozen(
        self, operation: ArchitectureOperation, frozen: FrozenCommit
    ) -> ArchitectureOperation:
        evidence: PublicationEvidence = await self.repository.inspect_operation(
            self.scope, self.binding.branch_ref or "", frozen
        )
        if operation.stage == OperationStage.GIT_PUBLISHED and not evidence.published:
            return await self.reconcile(
                operation,
                replace(
                    evidence,
                    reconciliation_required=True,
                    diagnostic="Recorded publication proof contradicts current Git refs",
                ),
            )
        if evidence.published:
            return await self.complete(operation, evidence)
        if evidence.reconciliation_required:
            return await self.reconcile(operation, evidence)
        if evidence.head_sha != frozen.expected_head:
            return await self.reject(
                operation,
                ArchitectureFailure("git_head_conflict", "Another publication won the branch CAS"),
            )
        return await self.write_and_publish(operation, frozen)

    async def write_and_publish(
        self, operation: ArchitectureOperation, frozen: FrozenCommit
    ) -> ArchitectureOperation:
        await self.repository.write_objects(self.scope, frozen)
        await self.events.reached("after_commit_write", frozen.operation_id)
        await self.repository.stage_commit(self.scope, frozen)
        await self.events.reached("after_staging_ref", frozen.operation_id)
        operation = replace(operation, stage=OperationStage.GIT_PREPARED)
        await self.save(operation)
        published: PublishRefResult = await self.repository.publish_ref(
            self.scope, self.binding.branch_ref or "", frozen.expected_head, frozen.planned_sha
        )
        await self.events.reached("after_ref_cas", frozen.operation_id)
        evidence = await self.repository.inspect_operation(
            self.scope, self.binding.branch_ref or "", frozen
        )
        if evidence.published:
            return await self.complete(operation, evidence)
        if evidence.reconciliation_required or published.published:
            return await self.reconcile(operation, evidence)
        return await self.reject(
            operation,
            ArchitectureFailure("git_head_conflict", "Another publication won the branch CAS"),
        )

    async def reconcile(
        self, operation: ArchitectureOperation, evidence: PublicationEvidence
    ) -> ArchitectureOperation:
        operation = replace(
            operation,
            recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED,
            evidence=evidence,
            diagnostic=evidence.diagnostic or "Git outcome requires reconciliation",
        )
        await self.save(operation)
        return operation

    async def complete(
        self, operation: ArchitectureOperation, evidence: PublicationEvidence
    ) -> ArchitectureOperation:
        frozen: FrozenCommit | None = operation.frozen
        if frozen is None:
            raise ArchitectureFailure("operation_corrupt", "Publication recipe is absent")
        store: ArchitectureStore
        if evidence.head_sha != frozen.planned_sha:
            async with self.context.open() as store:
                accessible: bool = await store.publication.revision_accessible(
                    operation.intent.binding, evidence.head_sha
                )
            if not accessible:
                evidence = replace(
                    evidence,
                    reconciliation_required=True,
                    diagnostic="Unregistered external branch HEAD",
                )
        operation = replace(operation, stage=OperationStage.GIT_PUBLISHED, evidence=evidence)
        await self.save(operation)
        result: PublicationResult = PublicationResult(
            operation_id=frozen.operation_id,
            task_id=operation.intent.binding.task_id,
            draft_version=operation.intent.draft_version or 0,
            commit_sha=frozen.planned_sha,
            tree_sha=frozen.tree_sha,
            model_digest=frozen.model_digest,
        )
        operation = replace(
            operation,
            stage=OperationStage.COMPLETED,
            outcome=OperationOutcome.SUCCEEDED,
            result=result,
            recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED
            if evidence.reconciliation_required
            else RecoveryStatus.READY,
            diagnostic=evidence.diagnostic,
        )
        async with self.context.open() as store:
            await store.publication.lock_task(self.scope.workspace_id)
            await store.finalize_source_pins(frozen.operation_id, frozen.planned_sha)
            await store.publication.complete_operation(operation, evidence.head_sha)
            await self.events.reached("before_result_sql_commit", frozen.operation_id)
        await self.repository.cleanup_staging(self.scope, frozen)
        return operation

    async def get_operation(self, operation_id: UUID) -> OperationView:
        store: ArchitectureStore
        async with self.context.open() as store:
            operation: ArchitectureOperation | None = await store.publication.find_operation(
                self.scope.workspace_id, operation_id
            )
        if operation is None:
            raise Missing("architecture_operation")
        return operation_view(operation)

    async def recover_operation(self, operation_id: UUID) -> OperationView:
        async with self.lock.acquire(self.scope.repository_id):
            store: ArchitectureStore
            async with self.context.open() as store:
                await store.publication.lock_task(self.scope.workspace_id)
                operation: ArchitectureOperation | None = await store.publication.find_operation(
                    self.scope.workspace_id, operation_id
                )
            if operation is None:
                raise Missing("architecture_operation")
            if operation.stage != OperationStage.COMPLETED:
                try:
                    operation = await (
                        self.resume_initialization(operation)
                        if operation.intent.command_kind == CommandKind.CREATE_TASK_BRANCH
                        else self.resume(operation)
                    )
                except ArchitectureFailure as error:
                    operation = replace(
                        operation,
                        recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED,
                        diagnostic=str(error),
                    )
                    await self.save(operation)
            return operation_view(operation)
