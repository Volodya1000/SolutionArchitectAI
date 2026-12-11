from uuid import UUID

from solution_architect_ai.domain.architecture.checks import CheckResult
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    ObjectKind,
    Relationship,
    Source,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.runtime_validation.context import (
    RuntimeValidationContext,
)
from solution_architect_ai.domain.architecture.runtime_validation.sources import (
    source_fact,
    validate_pin,
)


def catalogue(validation: RuntimeValidationContext) -> None:
    seen: set[UUID] = {
        item.id
        for collection in (
            validation.model.objects,
            validation.model.relationships,
            validation.model.sources,
            validation.model.decisions,
            validation.model.folders,
            validation.model.views,
        )
        for item in collection
    }
    collection: tuple[Requirement | ArchitectureRule | CheckResult, ...]
    item: Requirement | ArchitectureRule | CheckResult
    for collection in (
        validation.model.requirements,
        validation.model.rules,
        validation.model.checks,
    ):
        for item in collection:
            if item.id in seen:
                validation.issues.append(
                    ValidationIssue(
                        "duplicate_id", item.id, "id", "ID is already used in this model"
                    )
                )
            seen.add(item.id)
    record: ArchitectureObject | Relationship
    records: tuple[ArchitectureObject | Relationship, ...] = (
        *validation.model.objects,
        *validation.model.relationships,
    )
    for record in records:
        validation.quality(record.id, record.quality)
        validation.provenance(record.id, record.provenance)
        source_fact(validation, record.id, record.provenance)
    source: Source | SourcePin
    for source in validation.model.sources:
        if isinstance(source, SourcePin):
            validate_pin(validation, source.id, source, field_prefix="sources")
    _platforms(validation)
    _requirement_evidence(validation)


def _requirement_evidence(validation: RuntimeValidationContext) -> None:
    requirement_or_rule: Requirement | ArchitectureRule
    requirements_and_rules: tuple[Requirement | ArchitectureRule, ...] = (
        *validation.model.requirements,
        *validation.model.rules,
    )
    pin: SourcePin
    for requirement_or_rule in requirements_and_rules:
        if requirement_or_rule.revision < 1:
            validation.issues.append(
                ValidationIssue(
                    "invalid_revision",
                    requirement_or_rule.id,
                    "revision",
                    "Revision must be positive",
                )
            )
        for pin in requirement_or_rule.evidence:
            validate_pin(validation, requirement_or_rule.id, pin)


def _platforms(validation: RuntimeValidationContext) -> None:
    item: ArchitectureObject
    for item in validation.model.objects:
        if item.platform_id is not None:
            validation.reference(
                item.id, "platform_id", item.platform_id, {o.id for o in validation.model.objects}
            )
            if any(
                o.id == item.platform_id and o.kind != ObjectKind.PLATFORM
                for o in validation.model.objects
            ):
                validation.issues.append(
                    ValidationIssue(
                        "invalid_endpoint_type",
                        item.id,
                        "platform_id",
                        "Expected a platform object",
                    )
                )
