"""Invalidate derived state using the union of previous and candidate dependencies."""

from collections.abc import Iterable
from dataclasses import replace
from uuid import UUID

from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.checks import CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    Approval,
    ApprovalStatus,
    Provenance,
    Quality,
    QualityStatus,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    Relationship,
    Source,
    TaskArchitectureScope,
    View,
    ViewFolder,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)

type SubjectKey = tuple[SubjectKind, UUID]
type Subject = (
    ArchitectureObject
    | Relationship
    | Decision
    | Requirement
    | ArchitectureRule
    | Source
    | SourcePin
    | CheckResult
    | View
    | ViewFolder
    | TaskArchitectureScope
)
type Subjects = dict[SubjectKey, Subject]
type Dependencies = dict[SubjectKey, set[SubjectKey]]


def subject_records(model: ArchitectureModel) -> Subjects:
    records: Subjects = {}
    collections: tuple[tuple[SubjectKind, Iterable[Subject]], ...] = (
        (SubjectKind.OBJECT, model.objects),
        (SubjectKind.RELATIONSHIP, model.relationships),
        (SubjectKind.DECISION, model.decisions),
        (SubjectKind.REQUIREMENT, model.requirements),
        (SubjectKind.RULE, model.rules),
        (SubjectKind.SOURCE, model.sources),
        (SubjectKind.CHECK, model.checks),
        (SubjectKind.VIEW, model.views),
        (SubjectKind.FOLDER, model.folders),
    )
    kind: SubjectKind
    values: Iterable[Subject]
    value: Subject
    for kind, values in collections:
        for value in values:
            if not isinstance(value, TaskArchitectureScope):
                records[kind, value.id] = value
    if model.scope is not None:
        records[SubjectKind.SCOPE, model.scope.task_id] = model.scope
    return records


def provenance_inputs(provenance: Provenance) -> set[SubjectKey]:
    return (
        {(SubjectKind.SOURCE, identifier) for identifier in provenance.source_ids}
        | {(reference.kind, reference.id) for reference in provenance.subject_refs}
        | {(SubjectKind.REQUIREMENT, reference.id) for reference in provenance.requirement_refs}
        | {(SubjectKind.RULE, reference.id) for reference in provenance.rule_refs}
        | {(SubjectKind.DECISION, reference.id) for reference in provenance.decision_refs}
    )


def semantic_inputs(
    value: ArchitectureObject | Relationship | Decision, records: Subjects
) -> set[SubjectKey]:
    inputs: set[SubjectKey] = provenance_inputs(value.provenance)
    if isinstance(value, ArchitectureObject):
        inputs |= {
            (SubjectKind.OBJECT, identifier)
            for identifier in (value.owner_id, value.storage_id, value.platform_id)
            if identifier is not None
        }
    elif isinstance(value, Relationship):
        inputs |= {
            (SubjectKind.OBJECT, identifier)
            for identifier in (
                value.source_id,
                value.target_id,
                value.semantics.interface_id,
                *value.semantics.data_ids,
            )
            if identifier is not None
        }
        if value.semantics.interaction_id is not None:
            inputs.add((SubjectKind.RELATIONSHIP, value.semantics.interaction_id))
    else:
        inputs |= {(reference.kind, reference.id) for reference in value.subject_refs}
        inputs |= {(SubjectKind.REQUIREMENT, reference.id) for reference in value.requirement_refs}
        inputs |= {(SubjectKind.RULE, reference.id) for reference in value.rule_refs}
    if isinstance(value, ArchitectureObject | Relationship):
        inputs |= quality_inputs(value.quality, records)
    return inputs


def quality_inputs(value: Quality, records: Subjects) -> set[SubjectKey]:
    return {
        (SubjectKind.CHECK, identifier)
        for identifier in value.check_ids
        if not (
            isinstance(check := records.get((SubjectKind.CHECK, identifier)), CheckResult)
            and check.layout_dependent
        )
    }


def check_inputs(value: CheckResult, records: Subjects) -> set[SubjectKey]:
    inputs: set[SubjectKey] = {
        (reference.kind, reference.id)
        for reference in value.subject_refs
        if value.layout_dependent or reference.kind not in (SubjectKind.VIEW, SubjectKind.FOLDER)
    }
    inputs |= {(SubjectKind.SOURCE, identifier) for identifier in value.source_ids}
    inputs |= {(SubjectKind.RULE, reference.id) for reference in value.rule_refs}
    inputs |= quality_inputs(value.quality, records)
    inputs |= {
        key
        for key in records
        if key[1] in value.evaluated_scope
        and (value.layout_dependent or key[0] not in (SubjectKind.VIEW, SubjectKind.FOLDER))
    }
    return inputs


def subject_inputs(value: Subject, records: Subjects) -> set[SubjectKey]:
    if isinstance(value, ArchitectureObject | Relationship | Decision):
        return semantic_inputs(value, records)
    if isinstance(value, CheckResult):
        return check_inputs(value, records)
    if isinstance(value, Requirement | ArchitectureRule):
        return {(SubjectKind.SOURCE, source.id) for source in value.evidence}
    if isinstance(value, View):
        return (
            {(SubjectKind.OBJECT, node.object_id) for node in value.nodes}
            | {(SubjectKind.RELATIONSHIP, edge.relationship_id) for edge in value.edges}
            | {
                (SubjectKind.OBJECT, group.object_id)
                for group in value.groups
                if group.object_id is not None
            }
            | {(SubjectKind.VIEW, reference.target_view_id) for reference in value.references}
            | {(SubjectKind.FOLDER, value.folder_id)}
        )
    if isinstance(value, ViewFolder | TaskArchitectureScope):
        return container_inputs(value)
    return set()


def container_inputs(value: ViewFolder | TaskArchitectureScope) -> set[SubjectKey]:
    if isinstance(value, TaskArchitectureScope):
        return {(SubjectKind.OBJECT, identifier) for identifier in value.selected_object_ids}
    return {(SubjectKind.FOLDER, value.parent_id)} if value.parent_id is not None else set()


def reverse_dependencies(records: Subjects) -> Dependencies:
    dependencies: Dependencies = {}
    key: SubjectKey
    value: Subject
    input_key: SubjectKey
    for key, value in records.items():
        for input_key in subject_inputs(value, records):
            dependencies.setdefault(input_key, set()).add(key)
    return dependencies


def dependency_closure(dependencies: Dependencies, changed: set[SubjectKey]) -> set[SubjectKey]:
    affected: set[SubjectKey] = set(changed)
    pending: list[SubjectKey] = list(changed)
    key: SubjectKey
    dependent: SubjectKey
    while pending:
        key = pending.pop()
        for dependent in dependencies.get(key, set()):
            if dependent not in affected:
                affected.add(dependent)
                pending.append(dependent)
    return affected


def subject_reference(key: SubjectKey, records: Subjects) -> SubjectRef:
    value: Subject | None = records.get(key)
    revision: int = (
        value.revision
        if isinstance(
            value, ArchitectureObject | Relationship | Decision | Requirement | ArchitectureRule
        )
        else 1
    )
    return SubjectRef(key[0], key[1], revision)


def dependent_subjects(
    model: ArchitectureModel, changed: tuple[SubjectRef, ...]
) -> tuple[SubjectRef, ...]:
    """Return changed subjects and their transitive dependents, including cycles once."""
    records: Subjects = subject_records(model)
    affected: set[SubjectKey] = dependency_closure(
        reverse_dependencies(records), {(reference.kind, reference.id) for reference in changed}
    )
    return tuple(subject_reference(key, records) for key in sorted(affected, key=str))


def semantic_content(value: Subject) -> Subject:
    value = normalize_semantic_record(value)
    if isinstance(value, ArchitectureObject | Relationship):
        return replace(
            value, quality=Quality(check_ids=ordered(value.quality.check_ids)), approval=Approval()
        )
    if isinstance(value, Decision):
        return replace(value, approval=Approval(), freshness=Freshness.STALE)
    if isinstance(value, CheckResult):
        return replace(
            value,
            quality=Quality(check_ids=ordered(value.quality.check_ids)),
            freshness=Freshness.STALE,
        )
    return value


def ordered[ValueT](values: tuple[ValueT, ...]) -> tuple[ValueT, ...]:
    """Normalize ID sets for comparison without changing the candidate snapshot."""
    return tuple(sorted(values, key=repr))


def normalized_provenance(value: Provenance) -> Provenance:
    return replace(
        value,
        source_ids=ordered(value.source_ids),
        subject_refs=ordered(value.subject_refs),
        requirement_refs=ordered(value.requirement_refs),
        rule_refs=ordered(value.rule_refs),
        decision_refs=ordered(value.decision_refs),
    )


def normalize_semantic_record(value: Subject) -> Subject:
    if isinstance(value, ArchitectureObject):
        return replace(
            value,
            attributes=ordered(value.attributes),
            provenance=normalized_provenance(value.provenance),
        )
    if isinstance(value, Relationship):
        return replace(
            value,
            attributes=ordered(value.attributes),
            provenance=normalized_provenance(value.provenance),
            semantics=replace(value.semantics, data_ids=ordered(value.semantics.data_ids)),
        )
    if isinstance(value, Decision):
        return replace(
            value,
            provenance=normalized_provenance(value.provenance),
            subject_refs=ordered(value.subject_refs),
            requirement_refs=ordered(value.requirement_refs),
            rule_refs=ordered(value.rule_refs),
        )
    if isinstance(value, CheckResult):
        return replace(
            value,
            subject_refs=ordered(value.subject_refs),
            rule_refs=ordered(value.rule_refs),
            source_ids=ordered(value.source_ids),
            evaluated_scope=ordered(value.evaluated_scope),
        )
    return normalize_context_record(value)


def normalize_context_record(value: Subject) -> Subject:
    if isinstance(value, Requirement):
        return replace(
            value,
            evidence=ordered(value.evidence),
            coverage=replace(
                value.coverage,
                warnings=ordered(value.coverage.warnings),
                subject_ids=ordered(value.coverage.subject_ids),
            ),
        )
    if isinstance(value, ArchitectureRule):
        return replace(
            value,
            evidence=ordered(value.evidence),
            exceptions=ordered(
                tuple(
                    replace(exception, scope_ids=ordered(exception.scope_ids))
                    for exception in value.exceptions
                )
            ),
        )
    if isinstance(value, TaskArchitectureScope):
        return replace(
            value,
            context=ordered(value.context),
            selected_object_ids=ordered(value.selected_object_ids),
        )
    if isinstance(value, View):
        return replace(
            value,
            nodes=ordered(tuple(replace(node, style=ordered(node.style)) for node in value.nodes)),
            edges=ordered(tuple(replace(edge, style=ordered(edge.style)) for edge in value.edges)),
            references=ordered(value.references),
            groups=ordered(
                tuple(replace(group, node_ids=ordered(group.node_ids)) for group in value.groups)
            ),
        )
    return value


def normalized_analysis(value: AnalysisSnapshot | None) -> AnalysisSnapshot | None:
    if value is None:
        return None
    return replace(
        value,
        requirement_refs=ordered(value.requirement_refs),
        source_check_ids=ordered(value.source_check_ids),
        sources=ordered(value.sources),
        risks=ordered(value.risks),
        questions=ordered(
            tuple(
                replace(
                    question,
                    requirement_ids=ordered(question.requirement_ids),
                    source_fingerprints=ordered(question.source_fingerprints),
                    requirement_fingerprints=ordered(question.requirement_fingerprints),
                    requirement_basis_fingerprints=ordered(question.requirement_basis_fingerprints),
                )
                for question in value.questions
            )
        ),
        answers=ordered(
            tuple(
                replace(
                    answer,
                    requirement_ids=ordered(answer.requirement_ids),
                    source_versions=ordered(answer.source_versions),
                )
                for answer in value.answers
            )
        ),
    )


def global_content(model: ArchitectureModel) -> ArchitectureModel:
    """Compare tree metadata separately from normalized subjects and derived statuses."""
    return replace(
        model,
        objects=(),
        relationships=(),
        sources=(),
        decisions=(),
        folders=(),
        views=(),
        requirements=(),
        rules=(),
        checks=(),
        scope=None,
        selected_object_ids=ordered(model.selected_object_ids),
        analysis=normalized_analysis(model.analysis),
        check_report=replace(
            model.check_report, approval=Approval(), check_ids=ordered(model.check_report.check_ids)
        ),
    )


def stale_approval(value: Approval) -> Approval:
    status: ApprovalStatus = value.status
    if status in (ApprovalStatus.PENDING, ApprovalStatus.APPROVED):
        status = ApprovalStatus.STALE
    return replace(value, status=status)


def stale_quality(value: Quality) -> Quality:
    return replace(value, status=QualityStatus.NEEDS_REVIEW)


def invalidate_subject(value: Subject) -> Subject:
    if isinstance(value, ArchitectureObject | Relationship):
        return replace(
            value, quality=stale_quality(value.quality), approval=stale_approval(value.approval)
        )
    if isinstance(value, Decision):
        return replace(value, approval=stale_approval(value.approval), freshness=Freshness.STALE)
    if isinstance(value, CheckResult):
        return replace(value, quality=stale_quality(value.quality), freshness=Freshness.STALE)
    return value


def preserve_derived_state(value: Subject, previous: Subject | None) -> Subject:
    """Imported status fields cannot grant fresh results or human approval."""
    if isinstance(value, ArchitectureObject | Relationship):
        return preserve_catalogue_state(value, previous)
    if isinstance(value, Decision):
        if isinstance(previous, Decision):
            return replace(value, approval=previous.approval, freshness=previous.freshness)
        return invalidate_subject(value)
    if isinstance(value, CheckResult):
        if isinstance(previous, CheckResult):
            return replace(
                value,
                quality=preserve_quality_state(value.quality, previous.quality),
                freshness=previous.freshness,
            )
        return invalidate_subject(value)
    return value


def preserve_catalogue_state(
    value: ArchitectureObject | Relationship, previous: Subject | None
) -> ArchitectureObject | Relationship:
    if isinstance(previous, type(value)):
        return replace(
            value,
            quality=preserve_quality_state(value.quality, previous.quality),
            approval=previous.approval,
        )
    return replace(
        value, quality=stale_quality(value.quality), approval=stale_approval(value.approval)
    )


def preserve_quality_state(value: Quality, previous: Quality) -> Quality:
    if ordered(value.check_ids) == ordered(previous.check_ids):
        return previous
    return replace(
        value,
        status=QualityStatus.NEEDS_REVIEW,
        input_digest=previous.input_digest,
    )


def invalidate_changes(
    previous: ArchitectureModel, candidate: ArchitectureModel
) -> ArchitectureModel:
    old: Subjects = subject_records(previous)
    new: Subjects = subject_records(candidate)
    changed: set[SubjectKey] = {
        key
        for key in old.keys() | new.keys()
        if key not in old
        or key not in new
        or semantic_content(old[key]) != semantic_content(new[key])
    }
    dependencies: Dependencies = reverse_dependencies(old)
    key: SubjectKey
    dependents: set[SubjectKey]
    for key, dependents in reverse_dependencies(new).items():
        dependencies.setdefault(key, set()).update(dependents)
    affected: set[SubjectKey] = dependency_closure(dependencies, changed)
    return restore_model(candidate, previous, old, affected)


def restore_record(
    value: Subject, key: SubjectKey, old: Subjects, affected: set[SubjectKey]
) -> Subject:
    restored: Subject = preserve_derived_state(value, old.get(key))
    return invalidate_subject(restored) if key in affected else restored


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
            value := restore_record(item, (SubjectKind.OBJECT, item.id), old, affected),
            ArchitectureObject,
        )
    )
    relationships: tuple[Relationship, ...] = tuple(
        value
        for item in candidate.relationships
        if isinstance(
            value := restore_record(item, (SubjectKind.RELATIONSHIP, item.id), old, affected),
            Relationship,
        )
    )
    decisions: tuple[Decision, ...] = tuple(
        value
        for item in candidate.decisions
        if isinstance(
            value := restore_record(item, (SubjectKind.DECISION, item.id), old, affected), Decision
        )
    )
    checks: tuple[CheckResult, ...] = tuple(
        value
        for item in candidate.checks
        if isinstance(
            value := restore_record(item, (SubjectKind.CHECK, item.id), old, affected), CheckResult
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
            approval=stale_approval(previous.check_report.approval)
            if tree_changed
            else previous.check_report.approval,
        ),
    )
