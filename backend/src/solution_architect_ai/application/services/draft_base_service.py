from dataclasses import replace
from datetime import UTC, datetime
from hashlib import sha256

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.draft_mapping import draft_view
from solution_architect_ai.application.internal.architecture.draft_validation import (
    validate_draft_for_save,
)
from solution_architect_ai.application.internal.architecture.publication_identity import (
    request_digest,
)
from solution_architect_ai.application.internal.architecture.publication_lookup import (
    lookup_publication,
)
from solution_architect_ai.application.internal.architecture.revision_access import (
    read_authorized_revision,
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
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureStore,
)
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class DraftBaseService:
    def __init__(
        self,
        publication: ArchitecturePublicationService,
        history: ArchitectureHistoryService,
        drafts: ArchitectureService,
    ) -> None:
        if (
            drafts.actor.task_id != publication.binding.task_id
            or history.binding.task_id != publication.binding.task_id
            or drafts.workspace_id != publication.scope.workspace_id
            or history.scope != publication.scope
        ):
            raise ValueError("Base, history and draft service context must match")
        self.publication: ArchitecturePublicationService = publication
        self.history: ArchitectureHistoryService = history
        self.drafts: ArchitectureService = drafts

    async def review(self, head: str) -> DraftBaseReview:
        draft: DraftView = await self.drafts.get()
        if draft.model is None:
            raise ArchitectureFailure(
                "draft_not_restorable", "Repair draft before accepting another base"
            )
        revision: Revision = await read_authorized_revision(
            self.history.context,
            self.history.binding,
            self.history.repository,
            self.history.scope,
            head,
        )
        observed: str = await self.publication.repository.read_head(
            self.publication.scope, self.publication.binding.branch_ref or ""
        )
        if observed != head:
            raise ArchitectureFailure("git_head_conflict", "Review the current branch HEAD")
        diff: ModelDiff = await self.publication.repository.diff_model(
            self.publication.scope, head, draft.model
        )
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
            f"base-review-v1/{self.publication.scope.workspace_id}/{self.publication.scope.repository_id}\n{envelope}".encode()
        ).hexdigest()
        return review.model_copy(update={"reviewed_diff_digest": digest})

    async def accept(self, command: AcceptDraftBase) -> DraftView:
        self.publication.authorize(self.publication.binding.task_id, write=True)
        async with self.publication.lock.acquire(self.publication.scope.repository_id):
            digest: str = request_digest(
                self.publication.actor,
                self.publication.binding,
                CommandKind.ACCEPT_DRAFT_BASE,
                command.model_dump_json(),
            )
            replay: ArchitectureOperation | None = await lookup_publication(
                self.publication.context,
                self.publication.scope.workspace_id,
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
                self.history.context,
                self.history.binding,
                self.history.repository,
                self.history.scope,
                command.new_head,
            )
            return await self._append_accepted_base(command, digest, review, head)

    async def _append_accepted_base(
        self, command: AcceptDraftBase, digest: str, review: DraftBaseReview, head: Revision
    ) -> DraftView:
        store: ArchitectureStore
        async with self.publication.context.open() as store:
            binding: TaskBinding = await store.publication.lock_task(
                self.publication.scope.workspace_id
            )
            if binding.git_state != TaskGitState.READY or binding.head_sha != command.new_head:
                raise ArchitectureFailure("git_head_conflict", "Task base needs reconciliation")
            current: DraftRevision | None = await store.current(binding.task_id, lock=True)
            if (
                current is None
                or current.version != command.expected_version
                or current.base_head != command.old_base
            ):
                raise ArchitectureFailure("draft_version_conflict", "Draft changed after review")
            model: ArchitectureModel | None = self.drafts.codec.decode(
                current.canonical_json or current.raw_json
            ).model
            if model is None:
                raise ArchitectureFailure("draft_not_restorable", "Draft cannot be rebased")
            intent: PublicationIntent = PublicationIntent(
                command.operation_id,
                CommandKind.ACCEPT_DRAFT_BASE,
                binding,
                self.publication.actor,
                digest,
                digest,
                datetime.now(UTC),
                current.version,
                command.new_head,
                review.draft_digest,
                command.model_dump_json(),
            )
            operation: ArchitectureOperation = await store.publication.prepare_operation(intent)
            candidate: ArchitectureModel = invalidate_changes(head.model, model)
            canonical: str = self.drafts.codec.encode(candidate)
            revision: DraftRevision = await store.append(
                binding.task_id,
                current.version,
                canonical,
                canonical,
                validation=await validate_draft_for_save(
                    store, candidate, self.drafts.workspace_id
                ),
                base_head=command.new_head,
            )
            result: DraftView = draft_view(revision, self.drafts.codec)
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
