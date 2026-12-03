"""Editable draft checks cannot impersonate a durable architect acceptance."""

from uuid import UUID, uuid5

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.applicability_review import VALIDATOR
from solution_architect_ai.application.internal.architecture.design_serialization import digest_text
from solution_architect_ai.application.internal.architecture.proposal_review_context import (
    saved_applicability,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureStore,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


async def verify_applicability_acceptance(
    store: ArchitectureStore, model: ArchitectureModel, codec: ArchitectureCodec
) -> None:
    records: tuple[ProposalRecord, ...] = await store.accepted_applicability()
    checks: set[UUID] = {item.id for item in model.checks if item.validator_id == VALIDATOR}
    decisions: set[UUID] = {item.id for item in model.decisions}
    canonical: str = codec.encode(model)
    for record in records:
        identifier: UUID | None = verify_record(record, decisions, checks, canonical)
        if identifier is not None:
            checks.remove(identifier)
    if checks:
        raise ArchitectureFailure(
            "applicability_review_untrusted",
            "Проверка применимости требует атомарно принятого серверного предложения",
        )


def verify_record(
    record: ProposalRecord, decisions: set[UUID], checks: set[UUID], canonical: str
) -> UUID | None:
    review: ApplicabilityReview | None = saved_applicability(record)
    if review is None:
        return None
    decision_id: UUID = uuid5(
        record.view.task_id, f"component-responsibility/v1/{record.command.requirement_id}"
    )
    if review.id not in checks and decision_id not in decisions:
        return None
    if (
        review.id not in checks
        or decision_id not in decisions
        or canonical != record.candidate_json
        or digest_text(canonical) != record.view.accepted_digest
    ):
        raise ArchitectureFailure(
            "applicability_review_stale",
            "Принятое решение либо полный контекст изменились. Нужен явный пересмотр архитектора перед публикацией.",
        )
    return review.id


async def verify_draft_applicability(
    store: ArchitectureStore, revision: DraftRevision, codec: ArchitectureCodec
) -> None:
    model: ArchitectureModel | None = codec.decode(
        revision.canonical_json or revision.raw_json
    ).model
    if model is not None:
        await verify_applicability_acceptance(store, model, codec)
