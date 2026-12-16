"""A narrow append proof for already catalogued, formally separated responsibilities.

No general semantic independence is inferred. Each step must be an exact durable
acceptance, preserving the entire previous model after removing only the new
assignment, its audit and allocated view node. Unknown material obligations or
inter-assignment dependencies do not qualify.
"""

from dataclasses import replace
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.applicability.roles import (
    ROLE_VALIDATOR,
    forbidden_roles,
    responsibility_role,
)
from solution_architect_ai.application.internal.architecture.decisions.accepted_assignments import (
    AcceptedAssignment,
)
from solution_architect_ai.application.internal.models.design_agent_models import ReuseComponent
from solution_architect_ai.application.models.inbound.applicability_models import Applicability
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    View,
)
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


def _source_only_assignment(assignment: AcceptedAssignment) -> bool:
    requirement: Requirement = next(
        row
        for row in assignment.base.requirements
        if row.id == assignment.context.requirement_ref.id
    )
    if (
        requirement.category != RequirementCategory.FUNCTIONAL
        or assignment.context.previous_proposal is not None
        or assignment.context.discussion is not None
    ):
        return False
    if assignment.review is not None and any(
        choice.applicability != Applicability.NOT_APPLICABLE for choice in assignment.review.choices
    ):
        return False
    cited: set[str] = {
        citation.ref
        for citation in (
            *assignment.proposal.rationale.evidence,
            *assignment.proposal.alternative.evidence,
            *(
                citation
                for candidate in assignment.proposal.considered_candidates
                for citation in candidate.reason.evidence
            ),
        )
    }
    return all(
        alias.analysis_ref is None
        and alias.ref.kind in {SubjectKind.OBJECT, SubjectKind.REQUIREMENT, SubjectKind.RULE}
        and alias.pins
        and all(pin.evidence_status == EvidenceStatus.VERIFIED for pin in alias.pins)
        for alias in assignment.context.aliases
        if alias.alias in cited
    )


def _separated_roles(first: AcceptedAssignment, addition: AcceptedAssignment) -> bool:
    role: str | None = responsibility_role(first.context)
    other: str | None = responsibility_role(addition.context)
    if role is None or other is None or role == other:
        return False
    return any(
        rule.mandatory
        and not rule.exceptions
        and rule.formalization.validator_id == ROLE_VALIDATOR
        and rule.formalization.validator_version == "1"
        and forbidden_roles(rule, role) == {other}
        for rule in first.base.rules
    )


def _unlinked_component(assignment: AcceptedAssignment) -> bool:
    component: ArchitectureObject = next(
        row for row in assignment.candidate.objects if row.id == assignment.component_id
    )
    return not (
        component.storage_id
        or component.platform_id
        or component.provenance.subject_refs
        or component.provenance.decision_refs
        or component.quality.check_ids
    )


def _without_allocated_node(view: View, addition: AcceptedAssignment) -> View:
    if view.id != addition.record.scoped_command.view_id:
        return view
    allocated: UUID = uuid5(addition.record.view.proposal_id, "visual/component-responsibility/v1")
    return replace(view, nodes=tuple(node for node in view.nodes if node.id != allocated))


def _preserves_entire_basis(addition: AcceptedAssignment, codec: ArchitectureCodec) -> bool:
    audit_id: UUID | None = addition.review.id if addition.review else None
    projected: ArchitectureModel = replace(
        addition.candidate,
        decisions=tuple(
            row for row in addition.candidate.decisions if row.id != addition.decision_id
        ),
        checks=tuple(row for row in addition.candidate.checks if row.id != audit_id),
        views=tuple(_without_allocated_node(view, addition) for view in addition.candidate.views),
    )
    return codec.encode(projected) == addition.record.base_json


def independent_addition(
    first: AcceptedAssignment, addition: AcceptedAssignment, codec: ArchitectureCodec
) -> bool:
    if (
        first.context.requirement_ref.id == addition.context.requirement_ref.id
        or first.component_id == addition.component_id
        or not isinstance(addition.proposal.choice, ReuseComponent)
    ):
        return False
    if not (
        _source_only_assignment(first)
        and _source_only_assignment(addition)
        and _separated_roles(first, addition)
        and _unlinked_component(first)
        and _unlinked_component(addition)
    ):
        return False
    subjects: set[UUID] = {first.component_id, addition.component_id}
    if any(
        relation.source_id in subjects or relation.target_id in subjects
        for relation in addition.base.relationships
    ):
        return False
    return _preserves_entire_basis(addition, codec)
