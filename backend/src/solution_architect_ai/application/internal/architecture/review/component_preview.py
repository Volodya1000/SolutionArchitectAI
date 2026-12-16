from dataclasses import replace
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.applicability.review import (
    review_check,
)
from solution_architect_ai.application.internal.architecture.applicability.roles import (
    responsibility_role,
)
from solution_architect_ai.application.internal.architecture.evidence.provenance import (
    cited_provenance,
)
from solution_architect_ai.application.internal.architecture.evidence.references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.architecture.review.candidate_diff import (
    describe_candidate,
)
from solution_architect_ai.application.internal.architecture.review.validation import (
    identifier_conflict,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CreateInternalComponent,
    DesignProposal,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignBinding,
    DesignPreview,
)
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementContent,
    RequirementRefinement,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.commands import PutObject, PutView
from solution_architect_ai.domain.architecture.common import (
    Provenance,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    ObjectKind,
    View,
    ViewNode,
)
from solution_architect_ai.domain.architecture.operations import (
    apply_command,
    architecture_identifiers,
    insert_decision,
)


def assignment_candidate(
    context: DesignContext,
    result: DesignProposal,
    proposal_id: UUID,
    codec: ArchitectureCodec,
    applicability: ApplicabilityReview | None,
) -> DesignPreview:
    if context.model.scope is None:
        raise ValueError("A checked proposal requires a task scope")
    decision_id: UUID = uuid5(
        context.model.scope.task_id, f"component-responsibility/v1/{context.requirement_ref.id}"
    )
    component: ArchitectureObject = chosen_component(context, result, proposal_id)
    collision: UUID | None = _allocated_collision(context, result, component, decision_id)
    if collision is not None:
        return identifier_conflict(collision)
    candidate: ArchitectureModel = context.model
    bindings: tuple[DesignBinding, ...] = ()
    if isinstance(result.choice, CreateInternalComponent):
        candidate = apply_command(candidate, PutObject(component))
        bindings = (DesignBinding(result.choice.local_key, component.id),)
    decision: Decision = _build_decision(context, result, component, decision_id)
    if applicability is not None:
        if applicability.id in architecture_identifiers(candidate):
            return identifier_conflict(applicability.id)
        decision = replace(
            decision,
            provenance=replace(
                decision.provenance,
                subject_refs=(
                    *decision.provenance.subject_refs,
                    SubjectRef(SubjectKind.CHECK, applicability.id, 1),
                ),
            ),
        )
    candidate = insert_decision(candidate, decision)
    viewed: ArchitectureModel | DesignPreview = _add_component_to_view(
        candidate, context.view_id, component, proposal_id
    )
    if isinstance(viewed, DesignPreview):
        return viewed
    candidate = viewed
    if applicability is not None:
        candidate = replace(
            candidate, checks=(*candidate.checks, review_check(context, component, applicability))
        )
    return describe_candidate(context, candidate, proposal_id, codec, bindings)


def _add_component_to_view(
    candidate: ArchitectureModel, view_id: UUID, component: ArchitectureObject, proposal_id: UUID
) -> ArchitectureModel | DesignPreview:
    view: View = next(item for item in candidate.views if item.id == view_id)
    if not any(item.object_id == component.id for item in view.nodes):
        node: ViewNode = ViewNode(
            uuid5(proposal_id, "visual/component-responsibility/v1"), component.id
        )
        if node.id in architecture_identifiers(candidate):
            return identifier_conflict(node.id)
        candidate = apply_command(candidate, PutView(replace(view, nodes=(*view.nodes, node))))
    return candidate


def _allocated_collision(
    context: DesignContext,
    result: DesignProposal,
    component: ArchitectureObject,
    decision_id: UUID,
) -> UUID | None:
    allocated: set[UUID] = {decision_id}
    if isinstance(result.choice, CreateInternalComponent):
        allocated.add(component.id)
    occupied: set[UUID] = allocated & architecture_identifiers(context.model)
    return min(occupied, key=str) if occupied else None


def chosen_component(
    context: DesignContext,
    result: DesignProposal,
    proposal_id: UUID,
) -> ArchitectureObject:
    if isinstance(result.choice, ReuseComponent):
        return DesignReferenceResolver(context).resolve_object(result.choice.existing_ref)
    choice: CreateInternalComponent = result.choice
    role: str | None = responsibility_role(context)
    attributes: tuple[Attribute, ...] = (Attribute("responsibility", choice.responsibility),)
    if role is not None:
        attributes = (*attributes, Attribute("role", role))
    return ArchitectureObject(
        uuid5(proposal_id, f"component/v1/{choice.local_key}"),
        choice.name,
        ObjectKind.COMPONENT,
        _ai_provenance(context, result),
        attributes=attributes,
        owner_id=DesignReferenceResolver(context).resolve_object(choice.owner_ref).id,
    )


def _ai_provenance(context: DesignContext, result: DesignProposal) -> Provenance:
    cited: set[str] = {
        item.ref
        for item in (
            *result.rationale.evidence,
            *result.alternative.evidence,
            *(
                item
                for candidate in result.considered_candidates
                for item in candidate.reason.evidence
            ),
        )
    }
    return cited_provenance(context, result.rationale.statement, cited)


def _build_decision(
    context: DesignContext,
    result: DesignProposal,
    component: ArchitectureObject,
    decision_id: UUID,
) -> Decision:
    provenance: Provenance = _ai_provenance(context, result)
    return Decision(
        decision_id,
        f"{assignment_statement(context, component)}\n{result.rationale.statement}",
        f"{result.alternative.description}\n{result.alternative.consequences}\n"
        f"{result.alternative.boundaries}",
        provenance,
        status=DecisionStatus.ACCEPTED,
        requirement_refs=(context.requirement_ref,),
        rule_refs=provenance.rule_refs,
        subject_refs=(SubjectRef(SubjectKind.OBJECT, component.id, component.revision),),
    )


def assignment_statement(context: DesignContext, component: ArchitectureObject) -> str:
    if context.discussion is not None:
        refinement: RequirementRefinement = context.discussion.refinement
        content: RefinementContent = refinement.content
        return (
            f"Компонент {component.name} [{component.id}] отвечает за требование "
            f"[{context.requirement_ref.id}] по согласованной редакции №{refinement.revision} "
            f"[{refinement.id}].\n{content.text}\n"
            f"Область — {content.scope}\n"
            f"Условия — {content.conditions}\n"
            f"Отличия от BRD — {content.divergence}\n"
            f"Открытые вопросы — {content.open_remainder}"
        )
    requirement_text: str = next(
        item.normalized_text
        for item in context.model.requirements
        if item.id == context.requirement_ref.id
    )
    return (
        f"Component [{component.id}] is responsible for requirement "
        f"[{context.requirement_ref.id}] revision {context.requirement_ref.revision}: {requirement_text}"
    )
