from hashlib import sha256
from uuid import UUID

from pydantic import TypeAdapter
from sqlalchemy import Select, delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing, StoredDataCorrupt
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.outbound.analysis_models import (
    AnalysisSnapshotInput,
    RequirementInput,
    RuleInput,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.publication_protocols import (
    PublicationStore,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.persistence.architecture import revision_registry
from solution_architect_ai.persistence.architecture.analysis_queries import read_analysis_input
from solution_architect_ai.persistence.architecture.models import (
    AnalysisBindingRow,
    AnalysisImportRow,
    AnalysisRequirementMappingRow,
    ArchitectureDraftRow,
    ArchitectureRevisionRow,
    CatalogImportRow,
    SourcePublicationPinRow,
    SourceReservationRow,
)
from solution_architect_ai.persistence.architecture.operation_models import ArchitectureOperationRow
from solution_architect_ai.persistence.architecture.operation_store import (
    SqlAlchemyPublicationStore,
)
from solution_architect_ai.persistence.documents.document_store import SqlAlchemyDocumentStore
from solution_architect_ai.persistence.models import ProjectRow, TaskRow, WorkspaceRepositoryRow
from solution_architect_ai.persistence.proposals.mapping import proposal_record
from solution_architect_ai.persistence.proposals.models import ProposalRow
from solution_architect_ai.persistence.stored_data import read_stored_json_value


def analysis_payload_digest(actor: ActorContext, command: ImportAnalysis) -> str:
    return sha256(actor.id.bytes + command.model_dump_json().encode()).hexdigest()


def next_draft_base(task: TaskRow | None, current: DraftRevision | None) -> str | None:
    if task is not None and current is not None and task.published_draft_version == current.version:
        return task.published_head
    if current is not None:
        return current.base_head
    return task.head_sha if task is not None and task.git_state == "ready" else None


def revision_value(row: ArchitectureRevisionRow) -> DraftRevision:
    return DraftRevision(
        row.task_id,
        row.version,
        row.last_valid_version,
        row.raw_bytes.decode("utf-8"),
        row.canonical_json,
        read_stored_json_value(
            TypeAdapter(ValidationResult),
            row.validation_json,
            failure=StoredDataCorrupt("stored_architecture_validation_corrupt"),
        ),
        row.author_id,
        row.author_name,
        row.created_at,
        row.base_head,
    )


class SqlAlchemyArchitectureStore:
    async def revisions(self, task_id: UUID) -> tuple[DraftRevision, ...]:
        await self.authorize(task_id)
        rows: tuple[ArchitectureRevisionRow, ...] = tuple(
            await self.session.scalars(
                select(ArchitectureRevisionRow)
                .where(ArchitectureRevisionRow.task_id == task_id)
                .order_by(ArchitectureRevisionRow.version.desc())
            )
        )
        return tuple(revision_value(row) for row in rows)

    async def find_catalog_import(
        self, workspace_id: UUID, operation_id: UUID, digest: str
    ) -> DraftRevision | None:
        await self.authorize_workspace(workspace_id, write=True)
        row: CatalogImportRow | None = await self.session.get(
            CatalogImportRow, (workspace_id, operation_id)
        )
        if row is None:
            return None
        if row.task_id != self.actor.task_id or row.payload_digest != digest:
            raise ArchitectureFailure("operation_conflict", "Catalogue command changed")
        return await self.revision(self.actor.task_id, row.draft_version)

    async def save_catalog_import(
        self, workspace_id: UUID, operation_id: UUID, digest: str, version: int
    ) -> None:
        await self.authorize_workspace(workspace_id, write=True)
        self.session.add(
            CatalogImportRow(
                workspace_id=workspace_id,
                operation_id=operation_id,
                task_id=self.actor.task_id,
                payload_digest=digest,
                draft_version=version,
            )
        )
        await self.session.flush()

    async def accepted_proposals(self) -> tuple[ProposalRecord, ...]:
        workspace_id: UUID = await self.workspace_id(self.actor.task_id)
        await self.authorize_workspace(workspace_id)
        rows: tuple[ProposalRow, ...] = tuple(
            await self.session.scalars(
                select(ProposalRow).where(
                    ProposalRow.task_id == self.actor.task_id,
                    ProposalRow.workspace_id == workspace_id,
                    ProposalRow.state == "accepted",
                )
            )
        )
        return tuple(proposal_record(row) for row in rows)

    def __init__(self, session: AsyncSession, *, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor
        self.publication: PublicationStore = SqlAlchemyPublicationStore(session, actor)

    async def workspace_id(self, task_id: UUID) -> UUID:
        await self.authorize(task_id)
        workspace_id: UUID | None = await self.session.scalar(
            select(ProjectRow.workspace_id)
            .join(TaskRow, TaskRow.project_id == ProjectRow.id)
            .where(TaskRow.id == task_id)
        )
        if workspace_id is None:
            raise Missing("workspace")
        return workspace_id

    async def authorize_workspace(self, workspace_id: UUID, *, write: bool = False) -> None:
        await self.authorize(self.actor.task_id, write=write)
        if await self.workspace_id(self.actor.task_id) != workspace_id:
            raise Missing("workspace")

    async def register_requirement_revision(
        self, workspace_id: UUID, requirement: RequirementInput
    ) -> Requirement:
        await self.authorize_workspace(workspace_id, write=True)
        return await revision_registry.register_requirement_revision(
            self.session, workspace_id, requirement
        )

    async def register_rule_revision(self, workspace_id: UUID, rule: RuleInput) -> ArchitectureRule:
        await self.authorize_workspace(workspace_id, write=True)
        return await revision_registry.register_rule_revision(self.session, workspace_id, rule)

    async def validate_registered_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]:
        await self.authorize_workspace(workspace_id)
        return await revision_registry.validate_registered_revisions(
            self.session, workspace_id, model
        )

    async def register_model_revisions(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationIssue, ...]:
        await self.authorize_workspace(workspace_id, write=True)
        return await revision_registry.register_model_revisions(self.session, workspace_id, model)

    async def analysis_input(
        self, task_id: UUID, workspace_id: UUID, command: ImportAnalysis
    ) -> AnalysisSnapshotInput:
        await self.authorize(task_id)
        await self.authorize_workspace(workspace_id)
        return await read_analysis_input(self.session, self.actor, workspace_id, command)

    async def find_analysis_import(
        self, task_id: UUID, workspace_id: UUID, command: ImportAnalysis
    ) -> DraftRevision | None:
        await self.authorize(task_id, write=True)
        await self.authorize_workspace(workspace_id)
        await self.session.scalar(
            select(WorkspaceRepositoryRow)
            .where(WorkspaceRepositoryRow.workspace_id == workspace_id)
            .with_for_update()
        )
        if (
            await self.session.get(ArchitectureOperationRow, (workspace_id, command.operation_id))
            is not None
        ):
            raise ArchitectureFailure(
                "operation_payload_conflict",
                "Operation key belongs to another architecture command",
            )
        row: AnalysisImportRow | None = await self.session.get(
            AnalysisImportRow, (workspace_id, command.operation_id)
        )
        if row is None:
            return None
        if row.task_id != task_id:
            raise Missing("analysis_import")
        if row.payload_digest != analysis_payload_digest(self.actor, command):
            raise ArchitectureFailure(
                "operation_payload_conflict", "Analysis import payload or actor changed"
            )
        return await self.revision(task_id, row.draft_version)

    async def analysis_revision(self, task_id: UUID, run_id: UUID, cycle: int) -> DraftRevision:
        await self.authorize(task_id)
        binding: AnalysisBindingRow | None = await self.session.get(
            AnalysisBindingRow, (task_id, run_id, cycle)
        )
        if binding is None:
            raise Missing("analysis_snapshot")
        return await self.revision(task_id, binding.draft_version)

    async def append_analysis_snapshot(
        self,
        task_id: UUID,
        workspace_id: UUID,
        command: ImportAnalysis,
        selected: AnalysisSnapshotInput,
        model: ArchitectureModel,
        codec: ArchitectureCodec,
    ) -> DraftRevision:
        current: DraftRevision | None = await self.current(task_id, lock=True)
        replay: DraftRevision | None = await self.find_analysis_import(
            task_id, workspace_id, command
        )
        if replay is not None:
            return replay
        if (current.version if current else 0) != command.expected_version:
            raise ArchitectureFailure(
                "draft_version_conflict", "Reopen the current draft before importing"
            )
        fresh: AnalysisSnapshotInput = await self.analysis_input(task_id, workspace_id, command)
        if fresh.input_digest != selected.input_digest:
            raise ArchitectureFailure(
                "analysis_version_conflict", "Analysis changed during source verification"
            )
        binding: AnalysisBindingRow | None = await self.session.get(
            AnalysisBindingRow, (task_id, command.run_id, command.expected_cycle)
        )
        revision: DraftRevision
        if binding is not None:
            if binding.input_digest != selected.input_digest:
                raise ArchitectureFailure(
                    "analysis_snapshot_conflict", "This cycle is already frozen"
                )
            revision = await self.revision(task_id, binding.draft_version)
        else:
            validation: ValidationResult
            snapshot: AnalysisSnapshot
            validation, snapshot = await self.validate_analysis_snapshot(workspace_id, model)
            canonical: str = codec.encode(model)
            revision = await self.append(
                task_id,
                command.expected_version,
                canonical,
                canonical,
                validation=validation,
            )
            self.session.add(
                AnalysisBindingRow(
                    task_id=task_id,
                    run_id=command.run_id,
                    cycle=command.expected_cycle,
                    resume_version=command.expected_resume_version,
                    draft_version=revision.version,
                    input_digest=selected.input_digest,
                )
            )
            self.session.add_all(
                AnalysisRequirementMappingRow(
                    task_id=task_id,
                    run_id=command.run_id,
                    cycle=command.expected_cycle,
                    resume_version=command.expected_resume_version,
                    requirement_id=requirement.id,
                    workspace_id=workspace_id,
                    revision=requirement.revision,
                )
                for requirement in snapshot.requirement_refs
            )
        self.session.add(
            AnalysisImportRow(
                workspace_id=workspace_id,
                operation_id=command.operation_id,
                task_id=task_id,
                payload_digest=analysis_payload_digest(self.actor, command),
                draft_version=revision.version,
            )
        )
        await self.session.flush()
        return revision

    async def validate_analysis_snapshot(
        self, workspace_id: UUID, model: ArchitectureModel
    ) -> tuple[ValidationResult, AnalysisSnapshot]:
        validation: ValidationResult = validate_model(model)
        if not validation.valid or model.analysis is None or model.workspace_id != workspace_id:
            raise ArchitectureFailure(
                "analysis_model_invalid", "Repair the assembled model before accepting analysis"
            )
        registry_issues: tuple[ValidationIssue, ...] = await self.register_model_revisions(
            workspace_id, model
        )
        if registry_issues:
            raise ArchitectureFailure(
                "analysis_model_invalid", "Repair the assembled model before accepting analysis"
            )
        return validation, model.analysis

    async def reserve_sources(self, operation_id: UUID, version_ids: tuple[UUID, ...]) -> None:
        workspace_id: UUID = await self.workspace_id(self.actor.task_id)
        await self.authorize_workspace(workspace_id, write=True)
        repository_id: UUID | None = await self.session.scalar(
            select(WorkspaceRepositoryRow.repository_id).where(
                WorkspaceRepositoryRow.workspace_id == workspace_id
            )
        )
        if repository_id is None:
            raise Missing("repository")
        documents: SqlAlchemyDocumentStore = SqlAlchemyDocumentStore(
            self.session, task_id=self.actor.task_id
        )
        version_id: UUID
        for version_id in sorted(set(version_ids), key=str):
            await documents.get_version_in_workspace(version_id, workspace_id)
            if await documents.get_parse_in_workspace(version_id, workspace_id) is None:
                raise Missing("document_parse")
            await self.session.execute(
                insert(SourceReservationRow)
                .values(
                    workspace_id=workspace_id,
                    operation_id=operation_id,
                    version_id=version_id,
                    repository_id=repository_id,
                )
                .on_conflict_do_nothing()
            )

    async def finalize_source_pins(self, operation_id: UUID, commit_sha: str) -> None:
        workspace_id: UUID = await self.workspace_id(self.actor.task_id)
        await self.authorize_workspace(workspace_id)
        if not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")
        if len(commit_sha) != 40 or any(
            character not in "0123456789abcdef" for character in commit_sha
        ):
            raise ArchitectureFailure("invalid_commit_sha", "Expected a full Git commit SHA")
        rows: list[SourceReservationRow] = list(
            await self.session.scalars(
                select(SourceReservationRow)
                .where(
                    SourceReservationRow.workspace_id == workspace_id,
                    SourceReservationRow.operation_id == operation_id,
                )
                .with_for_update()
            )
        )
        row: SourceReservationRow
        for row in rows:
            await self.session.execute(
                insert(SourcePublicationPinRow)
                .values(
                    repository_id=row.repository_id,
                    commit_sha=commit_sha,
                    version_id=row.version_id,
                )
                .on_conflict_do_nothing()
            )
        await self.session.execute(
            delete(SourceReservationRow).where(
                SourceReservationRow.workspace_id == workspace_id,
                SourceReservationRow.operation_id == operation_id,
            )
        )

    async def authorize(self, task_id: UUID, *, write: bool = False) -> None:
        task: TaskRow | None = await self.session.get(TaskRow, task_id)
        if task_id != self.actor.task_id or task is None:
            raise Missing("task")
        if write and not self.actor.can_write:
            raise PermissionDenied("architecture_write_denied")
        if write and task.git_state == "reconciliation_required":
            raise ArchitectureFailure(
                "reconciliation_required", "Reconcile this task before writing"
            )

    async def current(self, task_id: UUID, *, lock: bool = False) -> DraftRevision | None:
        await self.authorize(task_id, write=lock)
        # A task-row lock also serializes the first save when no draft row exists yet.
        if lock:
            workspace_id: UUID = await self.workspace_id(task_id)
            await self.session.scalar(
                select(WorkspaceRepositoryRow)
                .where(WorkspaceRepositoryRow.workspace_id == workspace_id)
                .with_for_update()
            )
            locked_task: TaskRow | None = await self.session.scalar(
                select(TaskRow)
                .where(TaskRow.id == task_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if locked_task is None:
                raise Missing("task")
            await self.authorize(task_id, write=True)
        row: ArchitectureDraftRow | None = await self.session.get(
            ArchitectureDraftRow, task_id, populate_existing=lock
        )
        return await self.revision(task_id, row.version) if row is not None else None

    async def revision(self, task_id: UUID, version: int) -> DraftRevision:
        await self.authorize(task_id)
        row: ArchitectureRevisionRow | None = await self.session.get(
            ArchitectureRevisionRow, (task_id, version)
        )
        if row is None:
            raise Missing("architecture_revision")
        return revision_value(row)

    async def append(
        self,
        task_id: UUID,
        expected_version: int,
        raw_json: str,
        canonical_json: str | None,
        *,
        validation: ValidationResult,
        base_head: str | None = None,
    ) -> DraftRevision:
        current: DraftRevision | None = await self.current(task_id, lock=True)
        version: int = current.version if current is not None else 0
        if version != expected_version:
            raise ArchitectureFailure(
                "draft_version_conflict", "Reopen the current draft before saving"
            )
        await self.session.execute(
            insert(ArchitectureDraftRow)
            .values(task_id=task_id, version=version)
            .on_conflict_do_nothing(index_elements=[ArchitectureDraftRow.task_id])
        )
        query: Select[ArchitectureDraftRow] = (
            select(ArchitectureDraftRow)
            .where(ArchitectureDraftRow.task_id == task_id)
            .execution_options(populate_existing=True)
        )
        draft: ArchitectureDraftRow = (await self.session.scalars(query)).one()
        draft.version = version + 1
        last_valid: int | None = (
            draft.version
            if validation.valid
            else (current.last_valid_version if current is not None else None)
        )
        task: TaskRow | None = await self.session.get(TaskRow, task_id)
        next_base: str | None = (
            base_head if base_head is not None else next_draft_base(task, current)
        )
        row: ArchitectureRevisionRow = ArchitectureRevisionRow(
            task_id=task_id,
            version=draft.version,
            last_valid_version=last_valid,
            raw_bytes=raw_json.encode("utf-8"),
            canonical_json=canonical_json,
            validation_json=TypeAdapter(ValidationResult).dump_json(validation).decode(),
            author_id=self.actor.id,
            author_name=self.actor.name,
            base_head=next_base,
        )
        self.session.add(row)
        await self.session.flush()
        return revision_value(row)
