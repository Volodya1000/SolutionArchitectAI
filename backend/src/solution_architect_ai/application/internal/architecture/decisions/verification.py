"""Editable draft checks cannot impersonate a durable architect acceptance."""

from uuid import UUID, uuid5

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.applicability.review import (
    VALIDATOR,
)
from solution_architect_ai.application.internal.architecture.decisions.accepted_assignments import (
    AcceptedAssignment,
    accepted_assignment,
)
from solution_architect_ai.application.internal.architecture.decisions.independent_assignment import (
    independent_addition,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_review_context import (
    saved_applicability,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_store_protocols import (
    ArchitectureCatalogReader,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


async def verify_applicability_acceptance(
    store: ArchitectureCatalogReader, model: ArchitectureModel, codec: ArchitectureCodec
) -> None:
    records: tuple[ProposalRecord, ...] = await store.accepted_proposals()
    checks: set[UUID] = {item.id for item in model.checks if item.validator_id == VALIDATOR}
    decisions: set[UUID] = {item.id for item in model.decisions}
    canonical: str = codec.encode(model)
    for record in records:
        identifier: UUID | None = _verify_record(
            record, decisions, checks, canonical, records, codec
        )
        if identifier is not None:
            checks.remove(identifier)
    if checks:
        raise ArchitectureFailure(
            "applicability_review_untrusted",
            "Проверка применимости требует атомарно принятого серверного предложения",
        )


def _verify_record(
    record: ProposalRecord,
    decisions: set[UUID],
    checks: set[UUID],
    canonical: str,
    records: tuple[ProposalRecord, ...],
    codec: ArchitectureCodec,
) -> UUID | None:
    review: ApplicabilityReview | None = saved_applicability(record)
    if review is None:
        return None
    decision_id: UUID = uuid5(
        record.view.task_id, f"component-responsibility/v1/{record.scoped_command.requirement_id}"
    )
    if review.id not in checks and decision_id not in decisions:
        return None
    if (
        review.id not in checks
        or decision_id not in decisions
        or not _verified_chain(record, records, canonical, codec)
    ):
        raise ArchitectureFailure(
            "applicability_review_stale",
            "Принятое решение либо полный контекст изменились. Нужен явный пересмотр архитектора перед публикацией.",
        )
    return review.id


def _following_assignment(
    current: AcceptedAssignment,
    records: tuple[ProposalRecord, ...],
    codec: ArchitectureCodec,
) -> AcceptedAssignment | None:
    following: tuple[ProposalRecord, ...] = tuple(
        row
        for row in records
        if row.view.base_version == current.record.view.accepted_version
        and row.base_json == current.record.candidate_json
    )
    return accepted_assignment(following[0], codec) if len(following) == 1 else None


def matches_addition_chain(
    first: AcceptedAssignment,
    records: tuple[ProposalRecord, ...],
    canonical: str,
    codec: ArchitectureCodec,
) -> bool:
    current: AcceptedAssignment = first
    for _ in range(len(records) + 1):
        if current.record.candidate_json == canonical:
            return True
        addition: AcceptedAssignment | None = _following_assignment(current, records, codec)
        if addition is None or not independent_addition(first, addition, codec):
            return False
        current = addition
    return False


def _verified_chain(
    record: ProposalRecord,
    records: tuple[ProposalRecord, ...],
    canonical: str,
    codec: ArchitectureCodec,
) -> bool:
    try:
        first: AcceptedAssignment = accepted_assignment(record, codec)
        return matches_addition_chain(first, records, canonical, codec)
    except (ValueError, ArchitectureFailure):
        raise ArchitectureFailure(
            "applicability_review_untrusted",
            "Принятое основание не воспроизводится из неизменяемой серверной записи",
        ) from None


async def verify_draft_applicability(
    store: ArchitectureCatalogReader, revision: DraftRevision, codec: ArchitectureCodec
) -> None:
    model: ArchitectureModel | None = codec.decode(
        revision.canonical_json or revision.raw_json
    ).model
    if model is not None:
        await verify_applicability_acceptance(store, model, codec)
