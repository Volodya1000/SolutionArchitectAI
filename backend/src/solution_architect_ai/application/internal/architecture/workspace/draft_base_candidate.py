"""Keep exact accepted evidence only across publication of its own verified prefix."""

from solution_architect_ai.application.internal.architecture.publication.applicability_publication import (
    matches_addition_chain,
    verify_draft_applicability,
)
from solution_architect_ai.application.internal.architecture.publication.publication_assignments import (
    accepted_assignment,
)
from solution_architect_ai.application.internal.architecture.publication.publication_review import (
    draft_digest,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationOutcome,
    OperationStage,
    PublicationResult,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.publication_models import (
    ArchitectureOperation,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureStore,
)
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def _published_prefix(
    operation: ArchitectureOperation, current: DraftRevision, head: Revision
) -> bool:
    return (
        operation.stage == OperationStage.COMPLETED
        and operation.outcome == OperationOutcome.SUCCEEDED
        and isinstance(operation.result, PublicationResult)
        and operation.result.commit_sha == head.sha
        and operation.result.model_digest == head.model_digest
        and operation.intent.draft_version is not None
        and operation.intent.draft_version < current.version
        and operation.intent.expected_head == current.base_head
    )


async def _accepted_prefix(
    store: ArchitectureStore, current: DraftRevision, head: Revision
) -> DraftRevision | None:
    operation: ArchitectureOperation | None = await store.publication.published_operation(
        current.task_id, head.sha
    )
    if operation is not None and _published_prefix(operation, current, head):
        selected: DraftRevision = await store.revision(
            current.task_id, operation.intent.draft_version or 0
        )
        if (
            selected.base_head == current.base_head
            and draft_digest(selected) == operation.intent.selected_draft_digest
        ):
            return selected
    return None


async def base_candidate(
    store: ArchitectureStore,
    codec: ArchitectureCodec,
    current: DraftRevision,
    head: Revision,
    model: ArchitectureModel,
) -> ArchitectureModel:
    selected: DraftRevision | None = await _accepted_prefix(store, current, head)
    if selected is not None:
        records: tuple[ProposalRecord, ...] = await store.accepted_proposals()
        first: ProposalRecord | None = next(
            (
                row
                for row in records
                if row.view.accepted_version == selected.version
                and row.candidate_json == selected.canonical_json
            ),
            None,
        )
        exact_current: bool = any(
            row.view.accepted_version == current.version
            and row.candidate_json == current.canonical_json
            for row in records
        )
        if (
            first is not None
            and exact_current
            and matches_addition_chain(
                accepted_assignment(first, codec), records, current.canonical_json or "", codec
            )
        ):
            await verify_draft_applicability(store, current, codec)
            return model
    return invalidate_changes(head.model, model)
