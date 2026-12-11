from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Missing, StorageUnavailable
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.errors.document_errors import DocumentFailure
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.sources.source_models import (
    SourceVerification,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    Relationship,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import source_pin_input_digest
from solution_architect_ai.domain.requirements import EvidenceStatus


def _require_catalogue_pin(
    pin: SourcePin, catalogue: dict[UUID, SourcePin], *, verified: bool
) -> None:
    registered: SourcePin | None = catalogue.get(pin.id)
    if (
        registered is None
        or source_pin_input_digest(pin) != source_pin_input_digest(registered)
        or (verified and pin.evidence_status != EvidenceStatus.VERIFIED)
    ):
        raise ProposalFailure(
            ProposalErrorCode.SOURCE_PIN_UNVERIFIABLE,
            "Required evidence does not match its source catalogue",
        )


def _require_evidence_set(pins: tuple[SourcePin, ...], catalogue: dict[UUID, SourcePin]) -> None:
    if not pins:
        raise ProposalFailure(
            ProposalErrorCode.SOURCE_PIN_UNVERIFIABLE,
            "Required proposal evidence has no immutable source pin",
        )
    pin: SourcePin
    for pin in pins:
        _require_catalogue_pin(pin, catalogue, verified=True)


def validate_selected_requirement_evidence(
    model: ArchitectureModel, requirement_ref: EntityRevision
) -> None:
    requirement: Requirement | None = next(
        (
            record
            for record in model.requirements
            if EntityRevision(record.id, record.revision) == requirement_ref
        ),
        None,
    )
    if requirement is None:
        raise ProposalFailure(
            ProposalErrorCode.REQUIREMENT_CONFLICT,
            "The selected requirement revision is unavailable",
        )
    catalogue: dict[UUID, SourcePin] = {
        pin.id: pin for pin in model.sources if isinstance(pin, SourcePin)
    }
    _require_evidence_set(requirement.evidence, catalogue)


def _validate_required_evidence(model: ArchitectureModel, catalogue: dict[UUID, SourcePin]) -> None:
    evidence_sets: tuple[tuple[SourcePin, ...], ...] = tuple(
        rule.evidence for rule in model.rules if rule.mandatory
    )
    pins: tuple[SourcePin, ...]
    for pins in evidence_sets:
        _require_evidence_set(pins, catalogue)


def _validate_inline_evidence(model: ArchitectureModel, catalogue: dict[UUID, SourcePin]) -> None:
    # Even optional and historical evidence must designate the same immutable
    # fragment before its quotation can be returned as part of a saved proposal.
    records: tuple[Requirement | ArchitectureRule, ...] = (*model.requirements, *model.rules)
    record: Requirement | ArchitectureRule
    pin: SourcePin
    for record in records:
        for pin in record.evidence:
            _require_catalogue_pin(pin, catalogue, verified=False)


def _validate_provenance_source(source_pin: SourcePin | None, provenance_kind: str) -> None:
    if source_pin is None and provenance_kind != "source_fact":
        # Historical document-only references remain disclosed
        # limitations; they cannot serve as a verified catalogue fact.
        return
    if source_pin is None or source_pin.evidence_status != EvidenceStatus.VERIFIED:
        raise ProposalFailure(
            ProposalErrorCode.SOURCE_PIN_UNVERIFIABLE,
            "Catalogue evidence has no verified source pin",
        )


def _validate_provenance_sources(provenance: Provenance, catalogue: dict[UUID, SourcePin]) -> None:
    source_id: UUID
    for source_id in provenance.source_ids:
        _validate_provenance_source(catalogue.get(source_id), provenance.kind)


def required_source_pins(model: ArchitectureModel) -> tuple[SourcePin, ...]:
    catalogue: dict[UUID, SourcePin] = {
        pin.id: pin for pin in model.sources if isinstance(pin, SourcePin)
    }
    _validate_required_evidence(model, catalogue)
    _validate_inline_evidence(model, catalogue)
    catalogue_records: tuple[ArchitectureObject | Relationship | Decision, ...] = (
        *model.objects,
        *model.relationships,
        *model.decisions,
    )
    record: ArchitectureObject | Relationship | Decision
    for record in catalogue_records:
        _validate_provenance_sources(record.provenance, catalogue)
    return tuple(catalogue[source_id] for source_id in sorted(catalogue, key=str))


async def verify_proposal_sources(
    model: ArchitectureModel, scope: RepositoryScope, sources: SourcePinService
) -> None:
    pins: tuple[SourcePin, ...] = required_source_pins(model)
    try:
        results: tuple[SourceVerification, ...] = await sources.verify_source_pins(scope, pins)
    except (
        Missing,
        PermissionDenied,
        DocumentFailure,
        StorageUnavailable,
        OSError,
        TimeoutError,
    ):
        # Paths, storage keys and content from inaccessible documents must never
        # escape through a proposal diagnostic.
        raise ProposalFailure(
            ProposalErrorCode.SOURCE_PIN_UNVERIFIABLE,
            "Required source evidence is unavailable or unverifiable",
        ) from None
    if len(results) != len(pins) or any(
        not result.verified or result.source_id != pin.id
        for pin, result in zip(pins, results, strict=True)
    ):
        raise ProposalFailure(
            ProposalErrorCode.SOURCE_PIN_UNVERIFIABLE,
            "Required source evidence is unavailable or unverifiable",
        )
