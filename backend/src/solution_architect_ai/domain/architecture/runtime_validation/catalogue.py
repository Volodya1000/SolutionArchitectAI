from uuid import UUID

from solution_architect_ai.domain.architecture.checks import CheckResult
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    Decision,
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
from solution_architect_ai.domain.requirements import RequirementStatus
from solution_architect_ai.domain.values import FragmentCoverage, PositiveRevision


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
    seen.update(
        item.id
        for view in validation.model.views
        for collection in (view.nodes, view.edges, view.references, view.groups)
        for item in collection
    )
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
    _local_values(validation)
    _requirement_evidence(validation)


def _local_values(validation: RuntimeValidationContext) -> None:
    record: ArchitectureObject | Relationship | Decision | Requirement | ArchitectureRule
    records: tuple[
        ArchitectureObject | Relationship | Decision | Requirement | ArchitectureRule, ...
    ] = (
        *validation.model.objects,
        *validation.model.relationships,
        *validation.model.decisions,
        *validation.model.requirements,
        *validation.model.rules,
    )
    for record in records:
        try:
            PositiveRevision(record.revision)
        except ValueError as error:
            validation.issues.append(
                ValidationIssue("invalid_revision", record.id, "revision", str(error))
            )
    requirement: Requirement
    for requirement in validation.model.requirements:
        try:
            FragmentCoverage(
                requirement.coverage.total_fragments,
                requirement.coverage.processed_fragments,
                requirement.coverage.complete,
            )
        except ValueError as error:
            validation.issues.append(
                ValidationIssue("invalid_coverage", requirement.id, "coverage", str(error))
            )
        if requirement.status not in frozenset(RequirementStatus):
            validation.issues.append(
                ValidationIssue(
                    "invalid_status", requirement.id, "status", "Unknown requirement status"
                )
            )


def _requirement_evidence(validation: RuntimeValidationContext) -> None:
    requirement_or_rule: Requirement | ArchitectureRule
    requirements_and_rules: tuple[Requirement | ArchitectureRule, ...] = (
        *validation.model.requirements,
        *validation.model.rules,
    )
    pin: SourcePin
    for requirement_or_rule in requirements_and_rules:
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
