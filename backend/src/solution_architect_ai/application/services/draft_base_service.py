from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.publication.publication_journal import (
    lookup_publication,
    request_digest,
)
from solution_architect_ai.application.internal.architecture.workspace.architecture_reads import (
    read_authorized_revision,
    read_draft,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_base_candidate import (
    base_candidate,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_mapping import (
    draft_view,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_validation import (
    validate_draft_for_save,
)
from solution_architect_ai.application.internal.context.actor_context import ensure_can_write
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    AcceptDraftBase,
    DraftBaseReview,
)
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationOutcome,
    OperationStage,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
    CommandKind,
    PublicationIntent,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
    RepositoryLock,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class DraftBaseService:
    def __init__(
        self,
        context: ArchitectureTaskContext,
        codec: ArchitectureCodec,
        repository: ArchitectureRepository,
        lock: RepositoryLock,
    ) -> None:
        self._task: ArchitectureTaskContext = context
        self._codec: ArchitectureCodec = codec
        self._repository: ArchitectureRepository = repository
        self._lock: RepositoryLock = lock

    async def review(self, head: str) -> DraftBaseReview:
        draft: DraftView = await read_draft(
            self._task.store_context, self._codec, self._task.binding.task_id
        )
        if draft.model is None:
            raise ArchitectureFailure(
                "draft_not_restorable", "Repair draft before accepting another base"
            )
        revision: Revision = await read_authorized_revision(
            self._task,
            self._repository,
            head,
        )
        observed: str = await self._repository.read_head(
            self._task.scope, self._task.binding.branch_ref or ""
        )
        if observed != head:
            raise ArchitectureFailure("git_head_conflict", "Review the current branch HEAD")
        diff: ModelDiff = await self._repository.diff_model(self._task.scope, head, draft.model)
        review: DraftBaseReview = DraftBaseReview(
            task_id=draft.task_id,
            draft_version=draft.version,
            old_base=draft.base_head,
            new_head=head,
            draft_digest=sha256((draft.canonical_json or draft.raw_json).encode()).hexdigest(),
            head_model_digest=revision.model_digest,
            diff=diff,
            reviewed_diff_digest="",
        )
        envelope: str = review.model_dump_json(exclude={"reviewed_diff_digest"})
        digest: str = sha256(
            f"base-review-v1/{self._task.scope.workspace_id}/{self._task.scope.repository_id}\n{envelope}".encode()
        ).hexdigest()
        return review.model_copy(update={"reviewed_diff_digest": digest})

    async def accept(self, command: AcceptDraftBase) -> DraftView:
        ensure_can_write(self._task.actor)
        async with self._lock.acquire(self._task.scope.repository_id):
            digest: str = request_digest(
                self._task.actor,
                self._task.binding,
                CommandKind.ACCEPT_DRAFT_BASE,
                command.model_dump_json(),
            )
            replay: ArchitectureOperation | None = await lookup_publication(
                self._task.store_context,
                self._task.scope.workspace_id,
                command.operation_id,
                digest,
            )
            if replay is not None and isinstance(replay.result, DraftView):
                return replay.result
            review: DraftBaseReview = await self.review(command.new_head)
            if (
                review.draft_version != command.expected_version
                or review.old_base != command.old_base
                or review.reviewed_diff_digest != command.reviewed_diff_digest
            ):
                raise ArchitectureFailure("draft_base_conflict", "Draft or reviewed diff changed")
            head: Revision = await read_authorized_revision(
                self._task,
                self._repository,
                command.new_head,
            )
            return await self._append_accepted_base(command, digest, review, head)

    async def _append_accepted_base(
        self, command: AcceptDraftBase, digest: str, review: DraftBaseReview, head: Revision
    ) -> DraftView:
        store: ArchitectureStore
        async with self._task.store_context.open() as store:
            binding: TaskBinding = await store.publication.lock_task(self._task.scope.workspace_id)
            if binding.git_state != TaskGitState.READY or binding.head_sha != command.new_head:
                raise ArchitectureFailure("git_head_conflict", "Task base needs reconciliation")
            current: DraftRevision | None = await store.current(binding.task_id, lock=True)
            if (
                current is None
                or current.version != command.expected_version
                or current.base_head != command.old_base
            ):
                raise ArchitectureFailure("draft_version_conflict", "Draft changed after review")
            model: ArchitectureModel | None = self._codec.decode(
                current.canonical_json or current.raw_json
            ).model
            if model is None:
                raise ArchitectureFailure("draft_not_restorable", "Draft cannot be rebased")
            intent: PublicationIntent = PublicationIntent(
                command.operation_id,
                CommandKind.ACCEPT_DRAFT_BASE,
                binding,
                self._task.actor,
                digest,
                digest,
                datetime.now(UTC),
                current.version,
                command.new_head,
                review.draft_digest,
                command.model_dump_json(),
            )
            operation: ArchitectureOperation = await store.publication.prepare_operation(intent)
            candidate: ArchitectureModel = await base_candidate(
                store, self._codec, current, head, model
            )
            canonical: str = self._codec.encode(candidate)
            revision: DraftRevision = await store.append(
                binding.task_id,
                current.version,
                canonical,
                canonical,
                validation=await validate_draft_for_save(
                    store, candidate, self._task.binding.workspace_id
                ),
                base_head=command.new_head,
            )
            result: DraftView = draft_view(revision, self._codec)
            await store.publication.save_operation(
                replace(
                    operation,
                    inputs_ready=True,
                    stage=OperationStage.COMPLETED,
                    outcome=OperationOutcome.SUCCEEDED,
                    result=result,
                )
            )
            return result
