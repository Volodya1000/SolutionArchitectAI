"""New or changed call/data links must be coherent; legacy reads stay compatible."""

from uuid import UUID

from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Relationship,
    RelationshipKind,
)


def interaction_link_issues(
    base: ArchitectureModel, candidate: ArchitectureModel
) -> tuple[ValidationIssue, ...]:
    previous: dict[UUID, Relationship] = {item.id: item for item in base.relationships}
    current: dict[UUID, Relationship] = {item.id: item for item in candidate.relationships}
    issues: list[ValidationIssue] = []
    for flow in candidate.relationships:
        issue: ValidationIssue | None = _changed_link_issue(flow, previous, current)
        if issue is not None:
            issues.append(issue)
    return tuple(issues)


def _changed_link_issue(
    flow: Relationship, previous: dict[UUID, Relationship], current: dict[UUID, Relationship]
) -> ValidationIssue | None:
    if flow.kind != RelationshipKind.DATA_FLOW or flow.semantics.interaction_id is None:
        return None
    call: Relationship | None = current.get(flow.semantics.interaction_id)
    if call is None or call.kind != RelationshipKind.INTERACTION:
        return None
    if _retained_link(previous.get(flow.id), previous.get(call.id), flow, call):
        return None
    if {flow.source_id, flow.target_id} == {call.source_id, call.target_id}:
        return None
    return ValidationIssue(
        "interaction_endpoints_mismatch",
        flow.id,
        "semantics.interaction_id",
        "Новая или изменённая связь данных и вызова должна соединять одну пару участников; ответ может идти обратно",
    )


def _retained_link(
    old: Relationship | None, old_call: Relationship | None, flow: Relationship, call: Relationship
) -> bool:
    if old is None or old_call is None:
        return False
    return (
        old.source_id,
        old.target_id,
        old.semantics.interaction_id,
        old_call.source_id,
        old_call.target_id,
    ) == (
        flow.source_id,
        flow.target_id,
        flow.semantics.interaction_id,
        call.source_id,
        call.target_id,
    )
