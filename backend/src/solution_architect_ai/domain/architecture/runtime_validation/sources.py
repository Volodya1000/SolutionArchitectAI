from uuid import UUID

from solution_architect_ai.domain.architecture.checks import CheckOutcome, CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    EntityRevision,
    Provenance,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    Source,
)
from solution_architect_ai.domain.architecture.requirements import (
    SourcePin,
)
from solution_architect_ai.domain.architecture.runtime_validation.context import (
    RuntimeValidationContext,
)
from solution_architect_ai.domain.architecture.source_identity import (
    SOURCE_PIN_VALIDATOR_ID,
    SOURCE_PIN_VALIDATOR_VERSION,
    evidence_identity,
    pin_has_evidence,
    source_pin_input_digest,
)


def source_fact(validation: RuntimeValidationContext, owner: UUID, provenance: Provenance) -> None:
    if provenance.kind != "source_fact":
        return
    evidence_ids: set[UUID] = {
        pin.id
        for requirement in validation.model.requirements
        if EntityRevision(requirement.id, requirement.revision) in provenance.requirement_refs
        for pin in requirement.evidence
    }
    historical: bool = any(
        ref.id == requirement.id and 0 < ref.revision < requirement.revision
        for ref in provenance.requirement_refs
        for requirement in validation.model.requirements
    )
    if (
        not provenance.requirement_refs
        or not provenance.source_ids
        or (not historical and not set(provenance.source_ids).issubset(evidence_ids))
    ):
        validation.issues.append(
            ValidationIssue(
                "fact_evidence_missing",
                owner,
                "provenance",
                "A source fact requires an explicit Requirement revision and its SourcePin",
            )
        )


def validate_pin(
    validation: RuntimeValidationContext,
    owner: UUID,
    pin: SourcePin,
    *,
    field_prefix: str = "evidence",
) -> None:
    validation.reference(
        owner, f"{field_prefix}.id", pin.id, {source.id for source in validation.model.sources}
    )
    if len(pin.sha256) != 64 or any(c not in "0123456789abcdef" for c in pin.sha256):
        validation.issues.append(
            ValidationIssue(
                "invalid_digest",
                owner,
                f"{field_prefix}.sha256",
                "Expected a SHA-256 hex digest",
            )
        )
    if pin_has_evidence(pin) and pin.id != evidence_identity(
        pin.document_id, pin.version_id, pin.sha256, pin.fragment_id, pin.locator, pin.quote
    ):
        validation.issues.append(
            ValidationIssue(
                "source_identity_mismatch",
                owner,
                f"{field_prefix}.id",
                "Source ID does not bind this exact fragment, locator and quote",
            )
        )
    catalogue_source: SourcePin | Source | None = next(
        (source for source in validation.model.sources if source.id == pin.id), None
    )
    if catalogue_source is None:
        return
    origin_field: str
    inline_value: str
    catalogue_value: str
    for origin_field, inline_value, catalogue_value in (
        ("document_id", str(pin.document_id), str(catalogue_source.document_id)),
        ("version_id", str(pin.version_id), str(catalogue_source.version_id)),
        ("sha256", pin.sha256, catalogue_source.sha256),
    ):
        if inline_value != catalogue_value:
            validation.issues.append(
                ValidationIssue(
                    "source_origin_mismatch",
                    owner,
                    f"{field_prefix}.{origin_field}",
                    "Inline source origin contradicts the catalogue source with the same ID",
                )
            )

    if not isinstance(catalogue_source, SourcePin):
        validation.issues.append(
            ValidationIssue(
                "source_evidence_mismatch",
                owner,
                field_prefix,
                "Evidence requires a catalogue SourcePin, not a document-only source",
            )
        )
    elif (pin.fragment_id, pin.locator, pin.quote, pin.parser_version, pin.parse_digest) != (
        catalogue_source.fragment_id,
        catalogue_source.locator,
        catalogue_source.quote,
        catalogue_source.parser_version,
        catalogue_source.parse_digest,
    ):
        validation.issues.append(
            ValidationIssue(
                "source_evidence_mismatch",
                owner,
                field_prefix,
                "A source ID must designate exactly one fragment, locator, quote and saved parse",
            )
        )


def source_check(validation: RuntimeValidationContext, check: CheckResult) -> None:
    applies: bool = (
        check.validator_id == SOURCE_PIN_VALIDATOR_ID
        and check.validator_version == SOURCE_PIN_VALIDATOR_VERSION
        and check.result == CheckOutcome.PASSED
        and check.freshness == Freshness.CURRENT
    )
    if not applies:
        return
    pins: tuple[SourcePin, ...] = tuple(
        source
        for source in validation.model.sources
        if isinstance(source, SourcePin) and source.id in check.source_ids
    )
    valid: bool = False
    if len(pins) == 1:
        pin: SourcePin = pins[0]
        valid = (
            pin_has_evidence(pin)
            and check.source_ids == (pin.id,)
            and check.subject_refs == (SubjectRef(SubjectKind.SOURCE, pin.id),)
            and check.evaluated_scope == (pin.id,)
            and check.input_digest == source_pin_input_digest(pin)
        )
    if not valid:
        validation.issues.append(
            ValidationIssue(
                "source_check_input_mismatch",
                check.id,
                "input_digest",
                "A current source check must bind the exact catalogue evidence and evaluated scope",
            )
        )
