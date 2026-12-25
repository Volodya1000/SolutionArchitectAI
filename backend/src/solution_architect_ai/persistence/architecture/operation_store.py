from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing, StoredDataCorrupt
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationOutcome,
    OperationStage,
    PublicationResult,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import FrozenCommit
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.domain.task_branches import task_branch_ref
from solution_architect_ai.persistence.architecture.models import (
    AnalysisImportRow,
    ArchitectureDraftRow,
    ArchitectureRevisionRow,
    SourceReservationRow,
)
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.architecture.revision_queries import read_draft_revisions
from solution_architect_ai.persistence.models import ProjectRow, TaskRow, WorkspaceRepositoryRow
from solution_architect_ai.persistence.stored_data import read_stored_json_value
from solution_architect_ai.persistence.tasks.binding_mapping import read_task_binding


def operation_value(row: ArchitectureOperationRow) -> ArchitectureOperation:
    value: ArchitectureOperation = read_stored_json_value(
        TypeAdapter(ArchitectureOperation),
        row.value_json,
        failure=StoredDataCorrupt("architecture_operation_corrupt"),
    )
    if (
        row.intent_json,
        row.inputs_ready,
        row.stage,
        row.outcome,
        row.recovery_status,
        row.workspace_id,
        row.operation_id,
        row.task_id,
        row.repository_id,
        row.branch_ref,
        row.command_kind,
        row.request_digest,
        row.payload_digest,
        row.selected_draft_digest,
        row.draft_version,
        row.created_at,
    ) != (
        TypeAdapter(PublicationIntent).dump_json(value.intent).decode(),
        value.inputs_ready,
        value.stage,
        value.outcome,
        value.recovery_status,
        value.intent.binding.workspace_id,
        value.intent.operation_id,
        value.intent.binding.task_id,
        value.intent.binding.repository_id,
        value.intent.binding.branch_ref or "",
        value.intent.command_kind,
        value.intent.request_digest,
        value.intent.payload_digest,
        value.intent.selected_draft_digest,
        value.intent.draft_version,
        value.intent.created_at,
    ):
        raise StoredDataCorrupt("architecture_operation_corrupt")
    if value.frozen is not None and (
        row.commit_bytes != value.frozen.commit_bytes.encode()
        or row.planned_sha != value.frozen.planned_sha
        or row.frozen_json != TypeAdapter(FrozenCommit).dump_json(value.frozen).decode()
        or row.published_model_digest != value.frozen.model_digest
    ):
        raise StoredDataCorrupt("architecture_operation_corrupt")
    if value.frozen is None and any(
        item is not None
        for item in (row.commit_bytes, row.planned_sha, row.frozen_json, row.published_model_digest)
    ):
        raise StoredDataCorrupt("architecture_operation_corrupt")
    return value


class SqlAlchemyPublicationStore:
    """Journal queries share the owning ArchitectureStore session and transaction."""

    def __init__(self, session: AsyncSession, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor

    async def published_operation(self, task_id: UUID, sha: str) -> ArchitectureOperation | None:
        if task_id != self.actor.task_id:
            raise Missing("task")
        row: ArchitectureOperationRow | None = await self.session.scalar(
            select(ArchitectureOperationRow).where(
                ArchitectureOperationRow.task_id == task_id,
                ArchitectureOperationRow.command_kind == CommandKind.PUBLISH_DRAFT.value,
                ArchitectureOperationRow.planned_sha == sha,
                ArchitectureOperationRow.stage == OperationStage.COMPLETED.value,
                ArchitectureOperationRow.outcome == OperationOutcome.SUCCEEDED.value,
            )
        )
        return operation_value(row) if row is not None else None

    async def draft_revisions(self, task_id: UUID) -> tuple[DraftRevision, ...]:
        task: TaskRow | None = await self.session.get(TaskRow, task_id)
        if task_id != self.actor.task_id or task is None:
            raise Missing("task")
        return await read_draft_revisions(self.session, task_id)

    async def task_operations(self, task_id: UUID) -> tuple[ArchitectureOperation, ...]:
        if task_id != self.actor.task_id:
            raise Missing("task")
        rows: tuple[ArchitectureOperationRow, ...] = tuple(
            await self.session.scalars(
                select(ArchitectureOperationRow)
                .where(ArchitectureOperationRow.task_id == task_id)
                .order_by(
                    ArchitectureOperationRow.created_at.desc(),
                    ArchitectureOperationRow.operation_id,
                )
            )
        )
        return tuple(operation_value(row) for row in rows)

    async def repository_is_ready(self, workspace_id: UUID) -> bool:
        repository: WorkspaceRepositoryRow | None = await self.session.get(
            WorkspaceRepositoryRow, workspace_id
        )
        if repository is None:
            raise Missing("repository")
        if repository.provisioning_state == "ready":
            return True
        task_id: UUID | None = await self.session.scalar(
            select(TaskRow.id)
            .where(
                TaskRow.repository_id == repository.repository_id,
                or_(
                    TaskRow.branch_ref.is_not(None),
                    TaskRow.base_main_sha.is_not(None),
                    TaskRow.head_sha.is_not(None),
                    TaskRow.published_head.is_not(None),
                ),
            )
            .limit(1)
        )
        return task_id is not None

    async def resolve_binding(self, workspace_id: UUID) -> TaskBinding:
        task: TaskRow | None = await self.session.scalar(
            select(TaskRow)
            .join(ProjectRow, ProjectRow.id == TaskRow.project_id)
            .join(
                WorkspaceRepositoryRow,
                WorkspaceRepositoryRow.workspace_id == ProjectRow.workspace_id,
            )
            .where(
                TaskRow.id == self.actor.task_id,
                ProjectRow.workspace_id == workspace_id,
                TaskRow.repository_id == WorkspaceRepositoryRow.repository_id,
            )
        )
        if task is None:
            raise Missing("task")
        return read_task_binding(task, workspace_id, task.repository_id)

    async def architecture_status(self, workspace_id: UUID) -> TaskArchitectureStatus:
        binding: TaskBinding = await self.resolve_binding(workspace_id)
        task: TaskRow = (
            await self.session.scalars(select(TaskRow).where(TaskRow.id == binding.task_id))
        ).one()
        draft: ArchitectureDraftRow | None = await self.session.get(
            ArchitectureDraftRow, binding.task_id
        )
        revision: ArchitectureRevisionRow | None = (
            await self.session.get(ArchitectureRevisionRow, (binding.task_id, draft.version))
            if draft
            else None
        )
        pending: tuple[UUID, ...] = tuple(
            await self.session.scalars(
                select(ArchitectureOperationRow.operation_id).where(
                    ArchitectureOperationRow.task_id == binding.task_id,
                    ArchitectureOperationRow.stage != OperationStage.COMPLETED.value,
                )
            )
        )
        return TaskArchitectureStatus(
            binding,
            None,
            task.published_draft_version,
            task.published_head,
            draft.version if draft else None,
            revision.base_head if revision else None,
            pending,
            planned_branch_ref=(
                task_branch_ref(binding.task_id, task.title) if binding.branch_ref is None else None
            ),
        )

    async def revision_accessible(self, binding: TaskBinding, sha: str) -> bool:
        if sha == binding.base_main_sha:
            return True
        operation_id: UUID | None = await self.session.scalar(
            select(ArchitectureOperationRow.operation_id).where(
                ArchitectureOperationRow.task_id == binding.task_id,
                ArchitectureOperationRow.workspace_id == binding.workspace_id,
                ArchitectureOperationRow.planned_sha == sha,
                ArchitectureOperationRow.outcome == OperationOutcome.SUCCEEDED.value,
                ArchitectureOperationRow.stage == OperationStage.COMPLETED.value,
            )
        )
        return operation_id is not None

    async def draft_publications(
        self, task_id: UUID, draft_version: int
    ) -> tuple[PublicationResult, ...]:
        rows: list[ArchitectureOperationRow] = list(
            await self.session.scalars(
                select(ArchitectureOperationRow)
                .where(
                    ArchitectureOperationRow.task_id == task_id,
                    ArchitectureOperationRow.stage == OperationStage.COMPLETED.value,
                    ArchitectureOperationRow.outcome == OperationOutcome.SUCCEEDED.value,
                )
                .order_by(ArchitectureOperationRow.created_at)
            )
        )
        results: list[PublicationResult] = []
        row: ArchitectureOperationRow
        for row in rows:
            operation: ArchitectureOperation = operation_value(row)
            if operation.intent.draft_version == draft_version and isinstance(
                operation.result, PublicationResult
            ):
                results.append(operation.result)
        return tuple(results)

    async def lock_task(self, workspace_id: UUID) -> TaskBinding:
        await self.session.scalar(
            select(WorkspaceRepositoryRow)
            .where(WorkspaceRepositoryRow.workspace_id == workspace_id)
            .with_for_update()
        )
        await self.session.scalar(
            select(TaskRow)
            .where(TaskRow.id == self.actor.task_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return await self.resolve_binding(workspace_id)

    async def find_operation(
        self, workspace_id: UUID, operation_id: UUID
    ) -> ArchitectureOperation | None:
        row: ArchitectureOperationRow | None = await self.session.get(
            ArchitectureOperationRow, (workspace_id, operation_id), populate_existing=True
        )
        if row is None:
            return None
        if row.task_id != self.actor.task_id:
            raise Missing("architecture_operation")
        return operation_value(row)

    async def assert_key_available(self, intent: PublicationIntent) -> None:
        analysis: AnalysisImportRow | None = await self.session.get(
            AnalysisImportRow, (intent.binding.workspace_id, intent.operation_id)
        )
        creation: TaskRow | None = await self.session.scalar(
            select(TaskRow).where(
                TaskRow.creation_workspace_id == intent.binding.workspace_id,
                TaskRow.creation_operation_id == intent.operation_id,
            )
        )
        matching_creation: bool = (
            creation is not None
            and creation.id == intent.binding.task_id
            and intent.command_kind == CommandKind.CREATE_TASK_BRANCH
        )
        if analysis is not None or (creation is not None and not matching_creation):
            raise ArchitectureFailure(
                "operation_payload_conflict", "Operation key belongs to another command"
            )

    async def prepare_operation(self, intent: PublicationIntent) -> ArchitectureOperation:
        await self.lock_task(intent.binding.workspace_id)
        replay: ArchitectureOperation | None = await self.find_operation(
            intent.binding.workspace_id, intent.operation_id
        )
        if replay is not None:
            if replay.intent.request_digest != intent.request_digest:
                raise ArchitectureFailure("operation_payload_conflict", "Operation request changed")
            return replay
        await self.assert_key_available(intent)
        active: UUID | None = await self.session.scalar(
            select(ArchitectureOperationRow.operation_id).where(
                ArchitectureOperationRow.repository_id == intent.binding.repository_id,
                ArchitectureOperationRow.branch_ref == intent.binding.branch_ref,
                ArchitectureOperationRow.stage != OperationStage.COMPLETED.value,
            )
        )
        if active is not None:
            raise ArchitectureFailure(
                "publication_in_progress", "Recover the pending branch operation first"
            )
        value: ArchitectureOperation = ArchitectureOperation(
            intent, OperationStage.PREPARED, OperationOutcome.PENDING, RecoveryStatus.READY, False
        )
        await self.initialize_task_binding(intent)
        self.session.add(
            ArchitectureOperationRow(
                workspace_id=intent.binding.workspace_id,
                operation_id=intent.operation_id,
                task_id=intent.binding.task_id,
                repository_id=intent.binding.repository_id,
                branch_ref=intent.binding.branch_ref or "",
                command_kind=intent.command_kind.value,
                request_digest=intent.request_digest,
                payload_digest=intent.payload_digest,
                intent_json=TypeAdapter(PublicationIntent).dump_json(intent).decode(),
                selected_draft_digest=intent.selected_draft_digest,
                draft_version=intent.draft_version,
                inputs_ready=False,
                stage=value.stage.value,
                outcome=value.outcome.value,
                recovery_status=value.recovery_status.value,
                value_json=TypeAdapter(ArchitectureOperation).dump_json(value).decode(),
                created_at=intent.created_at,
            )
        )
        await self.session.flush()
        return value

    async def initialize_task_binding(self, intent: PublicationIntent) -> None:
        if intent.command_kind == CommandKind.CREATE_TASK_BRANCH:
            task: TaskRow | None = await self.session.get(TaskRow, intent.binding.task_id)
            if task is None:
                raise Missing("task")
            task.branch_ref = intent.binding.branch_ref
            task.git_state = "initializing"

    async def save_operation(self, operation: ArchitectureOperation) -> None:
        row: ArchitectureOperationRow = (
            await self.session.scalars(
                select(ArchitectureOperationRow)
                .where(
                    ArchitectureOperationRow.workspace_id == operation.intent.binding.workspace_id,
                    ArchitectureOperationRow.operation_id == operation.intent.operation_id,
                )
                .with_for_update()
            )
        ).one()
        previous: ArchitectureOperation = operation_value(row)
        try:
            previous.validate_successor(operation)
        except ValueError:
            raise StoredDataCorrupt("architecture_operation_corrupt") from None
        row.stage = operation.stage.value
        row.outcome = operation.outcome.value
        row.recovery_status = operation.recovery_status.value
        row.inputs_ready = operation.inputs_ready
        row.value_json = TypeAdapter(ArchitectureOperation).dump_json(operation).decode()
        if operation.recovery_status == RecoveryStatus.RECONCILIATION_REQUIRED:
            task: TaskRow | None = await self.session.get(TaskRow, operation.intent.binding.task_id)
            if task is not None:
                task.git_state = "reconciliation_required"
        if operation.frozen is not None:
            row.frozen_json = TypeAdapter(FrozenCommit).dump_json(operation.frozen).decode()
            row.commit_bytes = operation.frozen.commit_bytes.encode()
            row.planned_sha = operation.frozen.planned_sha
            row.published_model_digest = operation.frozen.model_digest
        await self.session.flush()

    async def complete_operation(
        self, operation: ArchitectureOperation, observed_head: str
    ) -> None:
        task: TaskRow | None = await self.session.get(TaskRow, operation.intent.binding.task_id)
        if task is None:
            raise Missing("task")
        task.head_sha = observed_head
        task.git_state = (
            "reconciliation_required"
            if operation.recovery_status == RecoveryStatus.RECONCILIATION_REQUIRED
            else "ready"
        )
        if operation.intent.command_kind == CommandKind.CREATE_TASK_BRANCH:
            task.base_main_sha = operation.intent.expected_head
        else:
            task.published_draft_version = operation.intent.draft_version
            task.published_head = operation.frozen.planned_sha if operation.frozen else None
        await self.save_operation(operation)

    async def release_sources(self, workspace_id: UUID, operation_id: UUID) -> None:
        await self.session.execute(
            delete(SourceReservationRow).where(
                SourceReservationRow.workspace_id == workspace_id,
                SourceReservationRow.operation_id == operation_id,
            )
        )

    async def pending_operations(self, workspace_id: UUID) -> tuple[ArchitectureOperation, ...]:
        rows: list[ArchitectureOperationRow] = list(
            await self.session.scalars(
                select(ArchitectureOperationRow)
                .where(
                    ArchitectureOperationRow.workspace_id == workspace_id,
                    ArchitectureOperationRow.stage != OperationStage.COMPLETED.value,
                )
                .order_by(ArchitectureOperationRow.created_at)
            )
        )
        return tuple(operation_value(row) for row in rows)

    async def mark_repository_ready(self, workspace_id: UUID) -> None:
        row: WorkspaceRepositoryRow | None = await self.session.get(
            WorkspaceRepositoryRow, workspace_id
        )
        if row is None:
            raise Missing("repository")
        row.provisioning_state = "ready"
