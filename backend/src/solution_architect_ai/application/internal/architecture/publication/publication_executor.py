import logging
from dataclasses import replace

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import ChatError
from solution_architect_ai.application.internal.architecture.publication.publication_journal import (
    save_publication,
)
from solution_architect_ai.application.internal.architecture.publication.publication_preparer import (
    PublicationPreparer,
)
from solution_architect_ai.application.internal.architecture.publication.publication_runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationFailure,
    OperationOutcome,
    OperationStage,
    PublicationResult,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskBinding,
)
from solution_architect_ai.application.models.outbound.git_models import (
    FrozenCommit,
    PublicationEvidence,
    PublishRefResult,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureStore,
)


class PublicationExecutor:
    def __init__(
        self,
        task: ArchitectureTaskContext,
        runtime: PublicationRuntime,
        preparer: PublicationPreparer,
    ) -> None:
        self.task: ArchitectureTaskContext = task
        self.runtime: PublicationRuntime = runtime
        self.preparer: PublicationPreparer = preparer

    async def _reject(
        self,
        operation: ArchitectureOperation,
        error: ArchitectureFailure,
        evidence: PublicationEvidence | None = None,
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
        async with self.task.store_context.open() as store:
            binding: TaskBinding = await store.publication.lock_task(self.task.scope.workspace_id)
            if evidence is not None:
                divergent: bool = binding.head_sha != evidence.head_sha
                operation = replace(
                    operation,
                    evidence=evidence,
                    recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED
                    if divergent
                    else operation.recovery_status,
                    diagnostic=(
                        f"Git HEAD {evidence.head_sha}; SQL HEAD {binding.head_sha}; "
                        f"expected HEAD {operation.intent.expected_head}; publication absent"
                    ),
                )
            await store.publication.save_operation(operation)
            await store.publication.release_sources(
                self.task.scope.workspace_id, operation.intent.operation_id
            )
        await self.cleanup_completed(operation)
        return operation

    async def resume(self, operation: ArchitectureOperation) -> ArchitectureOperation:
        if operation.stage == OperationStage.COMPLETED:
            await self.cleanup_completed(operation)
            return operation
        if not operation.inputs_ready:
            try:
                operation = await self.preparer.freeze(operation)
            except ArchitectureFailure as error:
                return await self._reject(operation, error)
        frozen: FrozenCommit | None = operation.frozen
        if frozen is None:
            raise ArchitectureFailure("operation_corrupt", "Publication recipe is absent")
        return await self._resume_frozen(operation, frozen)

    async def _resume_frozen(
        self, operation: ArchitectureOperation, frozen: FrozenCommit
    ) -> ArchitectureOperation:
        evidence: PublicationEvidence = await self.runtime.repository.inspect_operation(
            self.task.scope, self.task.binding.branch_ref or "", frozen
        )
        if operation.stage == OperationStage.GIT_PUBLISHED and not evidence.published:
            return await self._reconcile(
                operation,
                replace(
                    evidence,
                    reconciliation_required=True,
                    diagnostic="Recorded publication proof contradicts current Git refs",
                ),
            )
        if evidence.published:
            return await self._complete(operation, evidence)
        if evidence.reconciliation_required:
            return await self._reconcile(operation, evidence)
        if evidence.head_sha != frozen.expected_head:
            return await self._reject(
                operation,
                ArchitectureFailure("git_head_conflict", "Another publication won the branch CAS"),
                evidence,
            )
        return await self._write_and_publish(operation, frozen)

    async def _write_and_publish(
        self, operation: ArchitectureOperation, frozen: FrozenCommit
    ) -> ArchitectureOperation:
        await self.runtime.repository.write_objects(self.task.scope, frozen)
        await self.runtime.events.reached("after_commit_write", frozen.operation_id)
        await self.runtime.repository.stage_commit(self.task.scope, frozen)
        await self.runtime.events.reached("after_staging_ref", frozen.operation_id)
        operation = replace(operation, stage=OperationStage.GIT_PREPARED)
        await save_publication(self.task.store_context, self.task.scope.workspace_id, operation)
        published: PublishRefResult = await self.runtime.repository.publish_ref(
            self.task.scope,
            self.task.binding.branch_ref or "",
            frozen.expected_head,
            frozen.planned_sha,
        )
        await self.runtime.events.reached("after_ref_cas", frozen.operation_id)
        evidence = await self.runtime.repository.inspect_operation(
            self.task.scope, self.task.binding.branch_ref or "", frozen
        )
        if evidence.published:
            return await self._complete(operation, evidence)
        if evidence.reconciliation_required or published.published:
            return await self._reconcile(operation, evidence)
        return await self._reject(
            operation,
            ArchitectureFailure("git_head_conflict", "Another publication won the branch CAS"),
            evidence,
        )

    async def _reconcile(
        self, operation: ArchitectureOperation, evidence: PublicationEvidence
    ) -> ArchitectureOperation:
        operation = replace(
            operation,
            recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED,
            evidence=evidence,
            diagnostic=evidence.diagnostic or "Git outcome requires reconciliation",
        )
        await save_publication(self.task.store_context, self.task.scope.workspace_id, operation)
        return operation

    async def _complete(
        self, operation: ArchitectureOperation, evidence: PublicationEvidence
    ) -> ArchitectureOperation:
        frozen: FrozenCommit | None = operation.frozen
        if frozen is None:
            raise ArchitectureFailure("operation_corrupt", "Publication recipe is absent")
        store: ArchitectureStore
        if evidence.head_sha != frozen.planned_sha:
            async with self.task.store_context.open() as store:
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
        await save_publication(self.task.store_context, self.task.scope.workspace_id, operation)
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
        async with self.task.store_context.open() as store:
            await store.publication.lock_task(self.task.scope.workspace_id)
            await store.finalize_source_pins(frozen.operation_id, frozen.planned_sha)
            await store.publication.complete_operation(operation, evidence.head_sha)
            await self.runtime.events.reached("before_result_sql_commit", frozen.operation_id)
        await self.runtime.events.reached("before_staging_cleanup", frozen.operation_id)
        await self.cleanup_completed(operation)
        return operation

    async def cleanup_completed(self, operation: ArchitectureOperation) -> None:
        frozen: FrozenCommit | None = operation.frozen
        if frozen is None:
            return
        try:
            evidence: PublicationEvidence = await self.runtime.repository.inspect_operation(
                self.task.scope, operation.intent.binding.branch_ref or "", frozen
            )
            if evidence.reconciliation_required or evidence.published != (
                operation.outcome == OperationOutcome.SUCCEEDED
            ):
                raise ArchitectureFailure(
                    "reconciliation_required", "Completed outcome contradicts Git cleanup evidence"
                )
            await self.runtime.repository.cleanup_staging(
                self.task.scope, frozen, operation.intent.binding.branch_ref or "", evidence
            )
        except (ChatError, OSError, TimeoutError) as error:
            logging.getLogger(__name__).warning(
                "publication_staging_cleanup_pending operation=%s error=%s diagnostic=%s",
                operation.intent.operation_id,
                type(error).__name__,
                str(error),
            )
