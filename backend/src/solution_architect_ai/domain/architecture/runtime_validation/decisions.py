from uuid import UUID

from solution_architect_ai.domain.architecture.checks import CheckResult, Freshness
from solution_architect_ai.domain.architecture.model import (
    Decision,
)
from solution_architect_ai.domain.architecture.runtime_validation.context import (
    RuntimeValidationContext,
)
from solution_architect_ai.domain.architecture.runtime_validation.sources import (
    source_check,
)


def checks_and_decisions(validation: RuntimeValidationContext) -> None:
    rule_revisions: dict[UUID, int] = {item.id: item.revision for item in validation.model.rules}
    requirement_revisions: dict[UUID, int] = {
        item.id: item.revision for item in validation.model.requirements
    }
    check: CheckResult
    source_id: UUID
    for check in validation.model.checks:
        validation.quality(check.id, check.quality)
        source_check(validation, check)
        validation.subject_refs(
            check.id,
            "subject_refs",
            check.subject_refs,
            allow_historical=check.freshness == Freshness.STALE,
        )
        validation.revision_refs(
            check.id,
            "rule_refs",
            check.rule_refs,
            rule_revisions,
            allow_historical=check.freshness == Freshness.STALE,
        )
        for source_id in check.source_ids:
            validation.reference(
                check.id, "source_ids", source_id, {s.id for s in validation.model.sources}
            )
    decision: Decision
    for decision in validation.model.decisions:
        validation.provenance(decision.id, decision.provenance)
        validation.revision_refs(
            decision.id,
            "requirement_refs",
            decision.requirement_refs,
            requirement_revisions,
            allow_historical=decision.freshness == Freshness.STALE,
        )
        validation.revision_refs(
            decision.id,
            "rule_refs",
            decision.rule_refs,
            rule_revisions,
            allow_historical=decision.freshness == Freshness.STALE,
        )
        validation.subject_refs(
            decision.id,
            "subject_refs",
            decision.subject_refs,
            allow_historical=decision.freshness == Freshness.STALE,
        )
    check_id: UUID
    for check_id in validation.model.check_report.check_ids:
        validation.reference(
            None, "check_report.check_ids", check_id, {c.id for c in validation.model.checks}
        )
