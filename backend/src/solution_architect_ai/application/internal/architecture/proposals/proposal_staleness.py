"""Safely compare an original review with an accessible newer SQL draft."""

from hashlib import sha256

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
)
from solution_architect_ai.application.internal.architecture.review.candidate_diff import full_diff
from solution_architect_ai.application.internal.architecture.workspace.architecture_reads import (
    read_architecture_status,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalDelta,
    ProposalStaleBase,
    ProposalView,
)
from solution_architect_ai.application.models.inbound.task_models import TaskArchitectureStatus
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureProposalReader,
    DraftReader,
)


async def read_stale_base(
    record: ProposalRecord,
    preflight: ProposalPreflight,
    diagnostic: str,
    task: ArchitectureTaskContext[ArchitectureProposalReader],
    codec: ArchitectureCodec,
    repository: ArchitectureRepository,
) -> ProposalStaleBase | None:
    """Read sources before any writer lock; never read content from an external Git SHA."""
    store: DraftReader
    async with task.store_context.open() as store:
        current: DraftRevision | None = await store.current(task.binding.task_id)
    if current is None:
        return None
    raw: str = current.canonical_json or current.raw_json
    result: ProposalStaleBase = ProposalStaleBase(
        version=current.version, digest=sha256(raw.encode()).hexdigest(), diagnostic=diagnostic
    )
    try:
        status: TaskArchitectureStatus = await read_architecture_status(task, repository)
        result = result.model_copy(update={"observed_head": status.observed_head})
    except ArchitectureFailure:
        # The immutable SQL version remains useful when Git cannot be inspected.
        pass
    base: DecodedModel = codec.decode(record.base_json)
    decoded: DecodedModel = codec.decode(raw)
    if base.model is None or decoded.model is None or not decoded.validation.valid:
        return result.model_copy(update={"diagnostic": "proposal_comparison_unavailable"})
    try:
        await preflight.verify(decoded.model)
    except ArchitectureFailure:
        return result.model_copy(update={"diagnostic": "proposal_comparison_source_unavailable"})
    return result.model_copy(
        update={
            "diff": tuple(
                ProposalDelta(path=delta.path, before=delta.before, after=delta.after)
                for delta in full_diff(base.model, decoded.model)
            )
        }
    )


async def verify_stale_view(
    view: ProposalView,
    preflight: ProposalPreflight,
    task: ArchitectureTaskContext[ArchitectureProposalReader],
    codec: ArchitectureCodec,
) -> ProposalView:
    """A stored comparison may cite sources introduced after the original proposal."""
    comparison: ProposalStaleBase | None = view.stale_base
    if comparison is None or not comparison.diff:
        return view
    try:
        await _verify_comparison_sources(view, comparison, preflight, task, codec)
    except (ArchitectureFailure, Missing):
        return view.model_copy(
            update={
                "stale_base": comparison.model_copy(
                    update={
                        "diff": (),
                        "diagnostic": "proposal_comparison_source_unavailable",
                    }
                )
            }
        )
    return view


async def _verify_comparison_sources(
    view: ProposalView,
    comparison: ProposalStaleBase,
    preflight: ProposalPreflight,
    task: ArchitectureTaskContext[ArchitectureProposalReader],
    codec: ArchitectureCodec,
) -> None:
    store: DraftReader
    async with task.store_context.open() as store:
        revision: DraftRevision = await store.revision(view.task_id, comparison.version)
    canonical: str = revision.canonical_json or revision.raw_json
    decoded: DecodedModel = codec.decode(canonical)
    if (
        decoded.model is None
        or not decoded.validation.valid
        or sha256(canonical.encode()).hexdigest() != comparison.digest
    ):
        raise ArchitectureFailure("proposal_comparison_unavailable", "Comparison unavailable")
    await preflight.verify(decoded.model)
