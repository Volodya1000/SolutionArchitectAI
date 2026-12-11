from collections.abc import Iterable
from uuid import UUID

from solution_architect_ai.domain.architecture.checks import CheckResult
from solution_architect_ai.domain.architecture.common import (
    Provenance,
    Quality,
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
