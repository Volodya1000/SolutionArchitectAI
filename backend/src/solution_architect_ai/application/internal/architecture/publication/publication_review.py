"""Bind explicit snapshot selection to the exact task state and displayed diff."""

from hashlib import sha256

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    PublishDraft,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_repository_protocols import (
    ArchitectureDraftRepository,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def draft_digest(revision: DraftRevision) -> str:
    return sha256((revision.canonical_json or revision.raw_json).encode()).hexdigest()


def publication_command_json(command: PublishDraft) -> str:
    # Keep the historical current-publication request identity unchanged on upgrade.
    return command.model_dump_json(exclude={"selection"} if command.selection is None else set())


async def publication_review(
    binding: TaskBinding,
    current: DraftRevision,
    selected: DraftRevision,
    repository: ArchitectureDraftRepository,
    codec: ArchitectureCodec,
) -> DraftPublicationReview:
    scope: RepositoryScope = RepositoryScope(binding.workspace_id, binding.repository_id)
    head: str = binding.head_sha or ""
    model: ArchitectureModel | None = codec.decode(
        selected.canonical_json or selected.raw_json
    ).model
    if model is None:
        raise ArchitectureFailure("draft_not_restorable", "Repair the selected draft first")
    revision: Revision = await repository.read_revision(scope, head)
    review: DraftPublicationReview = DraftPublicationReview(
        task_id=binding.task_id,
        draft_version=selected.version,
        draft_base=selected.base_head,
        draft_digest=draft_digest(selected),
        current_draft_version=current.version,
        current_draft_base=current.base_head,
        current_draft_digest=draft_digest(current),
        expected_head=head,
        head_model_digest=revision.model_digest,
        diff=await repository.diff_model(scope, head, model),
        requires_base_review=selected.version != current.version,
        reviewed_diff_digest="",
    )
    envelope: str = review.model_dump_json(exclude={"reviewed_diff_digest"})
    digest: str = sha256(
        f"publication-review-v1/{scope.workspace_id}/{scope.repository_id}\n{envelope}".encode()
    ).hexdigest()
    return DraftPublicationReview.model_validate(
        review.model_dump() | {"reviewed_diff_digest": digest}
    )


def verify_publication_review(command: PublishDraft, review: DraftPublicationReview) -> None:
    if command.selection is None:
        return
    if command.selection.expected_current_version != review.current_draft_version:
        raise ArchitectureFailure("draft_version_conflict", "Current draft changed after review")
    if command.selection.selected_draft_digest != review.draft_digest:
        raise ArchitectureFailure("draft_digest_mismatch", "Selected draft digest differs")
    if command.selection.reviewed_diff_digest != review.reviewed_diff_digest:
        raise ArchitectureFailure("publication_review_conflict", "Review the selected diff again")
