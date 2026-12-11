from dataclasses import replace

from solution_architect_ai.domain.architecture.checks import CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    Approval,
    ApprovalStatus,
    Quality,
    QualityStatus,
    SubjectKind,
)
from solution_architect_ai.domain.architecture.dependency_graph import Subject, SubjectKey, Subjects
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    Relationship,
)
from solution_architect_ai.domain.architecture.semantic_comparison import global_content, ordered


def _stale_approval(value: Approval) -> Approval:
    status: ApprovalStatus = value.status
    if status in (ApprovalStatus.PENDING, ApprovalStatus.APPROVED):
        status = ApprovalStatus.STALE
    return replace(value, status=status)


def _stale_quality(value: Quality) -> Quality:
    return replace(value, status=QualityStatus.NEEDS_REVIEW)


def _invalidate_subject(value: Subject) -> Subject:
    if isinstance(value, ArchitectureObject | Relationship):
        return replace(
            value, quality=_stale_quality(value.quality), approval=_stale_approval(value.approval)
        )
    if isinstance(value, Decision):
        return replace(value, approval=_stale_approval(value.approval), freshness=Freshness.STALE)
    if isinstance(value, CheckResult):
        return replace(value, quality=_stale_quality(value.quality), freshness=Freshness.STALE)
    return value


def _preserve_derived_state(value: Subject, previous: Subject | None) -> Subject:
    """Imported status fields cannot grant fresh results or human approval."""
    if isinstance(value, ArchitectureObject | Relationship):
        return _preserve_catalogue_state(value, previous)
    if isinstance(value, Decision):
        if isinstance(previous, Decision):
            return replace(value, approval=previous.approval, freshness=previous.freshness)
        return _invalidate_subject(value)
    if isinstance(value, CheckResult):
        if isinstance(previous, CheckResult):
            return replace(
                value,
                quality=_preserve_quality_state(value.quality, previous.quality),
                freshness=previous.freshness,
            )
        return _invalidate_subject(value)
    return value


def _preserve_catalogue_state(
    value: ArchitectureObject | Relationship, previous: Subject | None
) -> ArchitectureObject | Relationship:
    if isinstance(previous, type(value)):
        return replace(
            value,
            quality=_preserve_quality_state(value.quality, previous.quality),
            approval=previous.approval,
        )
    return replace(
        value, quality=_stale_quality(value.quality), approval=_stale_approval(value.approval)
    )


def _preserve_quality_state(value: Quality, previous: Quality) -> Quality:
    if ordered(value.check_ids) == ordered(previous.check_ids):
        return previous
    return replace(
        value,
        status=QualityStatus.NEEDS_REVIEW,
        input_digest=previous.input_digest,
    )


def _restore_record(
    value: Subject, key: SubjectKey, old: Subjects, affected: set[SubjectKey]
) -> Subject:
    restored: Subject = _preserve_derived_state(value, old.get(key))
    return _invalidate_subject(restored) if key in affected else restored


def restore_model(
    candidate: ArchitectureModel,
    previous: ArchitectureModel,
    old: Subjects,
    affected: set[SubjectKey],
) -> ArchitectureModel:
    # Only records with derived state are replaced; order and layout remain the candidate's.
    objects: tuple[ArchitectureObject, ...] = tuple(
        value
        for item in candidate.objects
        if isinstance(
            value := _restore_record(item, (SubjectKind.OBJECT, item.id), old, affected),
            ArchitectureObject,
        )
    )
    relationships: tuple[Relationship, ...] = tuple(
        value
        for item in candidate.relationships
        if isinstance(
            value := _restore_record(item, (SubjectKind.RELATIONSHIP, item.id), old, affected),
            Relationship,
        )
    )
    decisions: tuple[Decision, ...] = tuple(
        value
        for item in candidate.decisions
        if isinstance(
            value := _restore_record(item, (SubjectKind.DECISION, item.id), old, affected), Decision
        )
    )
    checks: tuple[CheckResult, ...] = tuple(
        value
        for item in candidate.checks
        if isinstance(
            value := _restore_record(item, (SubjectKind.CHECK, item.id), old, affected), CheckResult
        )
    )
    tree_changed: bool = bool(affected) or global_content(candidate) != global_content(previous)
    return replace(
        candidate,
        objects=objects,
        relationships=relationships,
        decisions=decisions,
        checks=checks,
        check_report=replace(
            candidate.check_report,
            approval=_stale_approval(previous.check_report.approval)
            if tree_changed
            else previous.check_report.approval,
        ),
    )
