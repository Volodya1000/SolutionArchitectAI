from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.decisions.verification import (
    verify_applicability_acceptance,
    verify_draft_applicability,
)
from solution_architect_ai.application.internal.architecture.publication.publication_candidate import (
    selected_model,
    verified_candidate,
)
from solution_architect_ai.application.internal.architecture.publication.publication_journal import (
    save_publication,
)
from solution_architect_ai.application.internal.architecture.publication.publication_review import (
    publication_command_json,
    publication_review,
    verify_publication_review,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.serialization import draft_digest
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    OperationFailure,
    OperationOutcome,
    OperationStage,
    PublishDraft,
    RecoveryStatus,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
    PublicationEvidence,
)
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitecturePublicationStore,
    ArchitectureSourcePins,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin


class PublicationPreparer:
    def __init__(
        self,
        task: ArchitectureTaskContext[ArchitecturePublicationStore],
        codec: ArchitectureCodec,
        runtime: PublicationRuntime,
    ) -> None:
        self.task: ArchitectureTaskContext[ArchitecturePublicationStore] = task
        self.codec: ArchitectureCodec = codec
        self.runtime: PublicationRuntime = runtime

    async def prepare(self, command: PublishDraft, digest: str) -> ArchitectureOperation:
        observed: str = await self.runtime.repository.read_head(
            self.task.scope, self.task.binding.branch_ref or ""
        )
        store: ArchitecturePublicationStore
        async with self.task.store_context.open() as store:
            binding: TaskBinding = await store.publication.lock_task(self.task.scope.workspace_id)
            if binding.git_state != TaskGitState.READY:
                raise ArchitectureFailure("reconciliation_required", "Task branch is not ready")
            if binding.head_sha != observed:
                return await self._record_head_conflict(store, binding, command, digest, observed)
            if observed != command.expected_head:
                raise ArchitectureFailure(
                    "git_head_conflict", "Task HEAD changed; review its new base"
                )
            selected: DraftRevision = await self._select_revision(store, binding, command)
            if selected.base_head != observed:
                raise ArchitectureFailure(
                    "draft_base_conflict", "Review and accept the current branch base first"
                )
            await verify_draft_applicability(store, selected, self.codec)
            selected_digest: str = draft_digest(selected)
            intent: PublicationIntent = PublicationIntent(
                command.operation_id,
                CommandKind.PUBLISH_DRAFT,
                binding,
                self.task.actor,
                digest,
                sha256(f"{digest}/{selected_digest}".encode()).hexdigest(),
                datetime.now(UTC),
                selected.version,
                observed,
                selected_digest,
                publication_command_json(command),
            )
            operation: ArchitectureOperation = await store.publication.prepare_operation(intent)
            await self._reserve_candidate_sources(store, selected, command.operation_id)
            return operation

    async def _select_revision(
        self, store: ArchitecturePublicationStore, binding: TaskBinding, command: PublishDraft
    ) -> DraftRevision:
        current: DraftRevision | None = await store.current(binding.task_id, lock=True)
        expected: int = (
            command.selection.expected_current_version
            if command.selection is not None
            else command.draft_version
        )
        if current is None or current.version != expected:
            raise ArchitectureFailure(
                "draft_version_conflict", "Current draft changed; review publication again"
            )
        selected: DraftRevision = await store.revision(binding.task_id, command.draft_version)
        if command.selection is not None:
            review: DraftPublicationReview = await publication_review(
                binding, current, selected, self.runtime.repository, self.codec
            )
            verify_publication_review(command, review)
        return selected

    async def _record_head_conflict(
        self,
        store: ArchitecturePublicationStore,
        binding: TaskBinding,
        command: PublishDraft,
        digest: str,
        observed: str,
    ) -> ArchitectureOperation:
        operation: ArchitectureOperation = await store.publication.prepare_operation(
            PublicationIntent(
                command.operation_id,
                CommandKind.PUBLISH_DRAFT,
                binding,
                self.task.actor,
                digest,
                digest,
                datetime.now(UTC),
                None,
                command.expected_head,
                None,
                publication_command_json(command),
            )
        )
        operation = replace(
            operation,
            stage=OperationStage.COMPLETED,
            outcome=OperationOutcome.CONFLICT,
            recovery_status=RecoveryStatus.RECONCILIATION_REQUIRED,
            error=OperationFailure(
                operation_id=command.operation_id,
                status_code=409,
                code="git_head_conflict",
                message="Git and SQL task HEADs differ",
            ),
            evidence=PublicationEvidence(False, observed, None, None, False, False),
            diagnostic=(
                f"Git HEAD {observed}; SQL HEAD {binding.head_sha}; "
                f"expected HEAD {command.expected_head}; publication absent"
            ),
        )
        await store.publication.save_operation(operation)
        return operation

    async def _reserve_candidate_sources(
        self, store: ArchitectureSourcePins, revision: DraftRevision, operation_id: UUID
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
        store: ArchitecturePublicationStore
        async with self.task.store_context.open() as store:
            revision: DraftRevision = await store.revision(
                intent.binding.task_id, intent.draft_version or 0
            )
            if revision.base_head != intent.expected_head:
                raise ArchitectureFailure("draft_base_conflict", "Selected draft base changed")
            if (
                sha256((revision.canonical_json or revision.raw_json).encode()).hexdigest()
                != intent.selected_draft_digest
            ):
                raise ArchitectureFailure(
                    "draft_digest_mismatch", "Selected immutable draft changed"
                )
            model: ArchitectureModel = selected_model(self.codec, revision, intent)
            await verify_applicability_acceptance(store, model, self.codec)
            if await store.validate_registered_revisions(self.task.scope.workspace_id, model):
                raise ArchitectureFailure(
                    "architecture_model_invalid", "Registered revisions do not match"
                )
        candidate: ArchitectureModel = await verified_candidate(model, intent, self.runtime.sources)
        command: PublishDraft = PublishDraft.model_validate_json(intent.command_json)
        frozen: FrozenCommit = self.runtime.repository.plan_commit(
            self.task.scope,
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
        operation = operation.freeze(frozen)
        await save_publication(self.task.store_context, self.task.scope.workspace_id, operation)
        await self.runtime.events.reached("after_recipe_freeze", intent.operation_id)
        return operation
