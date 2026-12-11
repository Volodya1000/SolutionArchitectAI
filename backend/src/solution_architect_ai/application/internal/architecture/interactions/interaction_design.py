"""Apply validated interface/call intentions to an immutable candidate copy."""

from dataclasses import replace
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    merged_attributes,
)
from solution_architect_ai.application.internal.architecture.data.data_design import (
    allocated_id,
    put_flow_in_views,
)
from solution_architect_ai.application.internal.architecture.design.design_provenance import (
    cited_provenance,
)
from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.architecture.publication.applicability_review import (
    review_subjects_check,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignInteractionProposal,
    InteractionOperation,
    InterfaceOperation,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignBinding
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.commands import PutRelationship, PutView
from solution_architect_ai.domain.architecture.common import Provenance, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    DecisionStatus,
    ObjectKind,
    Relationship,
    RelationshipKind,
    RendererProfile,
    View,
)
from solution_architect_ai.domain.architecture.operations import (
    apply_command,
    architecture_identifiers,
    insert_decision,
    replace_record,
)


def _proposed_interface(
    context: DesignContext, operation: InterfaceOperation, proposal_id: UUID, provenance: Provenance
) -> ArchitectureObject:
    previous: ArchitectureObject | None = (
        DesignReferenceResolver(context).resolve_object(
            operation.existing_ref, object_kind=ObjectKind.INTERFACE
        )
        if operation.existing_ref
        else None
    )
    value: ArchitectureObject = previous or ArchitectureObject(
        allocated_id(context, proposal_id, "interface", operation.local_key),
        operation.name,
        ObjectKind.INTERFACE,
        provenance,
    )
    return replace(
        value,
        name=operation.name,
        provenance=_merged_provenance(value.provenance, provenance),
        owner_id=DesignReferenceResolver(context).resolve_object(operation.owner_ref).id,
        attributes=merged_attributes(
            value.attributes,
            {
                "protocol": operation.protocol,
                "port": str(operation.port) if operation.port is not None else None,
                "security": operation.security,
            },
        ),
        revision=value.revision + 1 if previous else 1,
    )


def _proposed_interaction(
    context: DesignContext,
    operation: InteractionOperation,
    proposal_id: UUID,
    provenance: Provenance,
    bindings: dict[str, UUID],
) -> Relationship:
    previous: Relationship | None = (
        DesignReferenceResolver(context).resolve_interaction(operation.existing_ref)
        if operation.existing_ref
        else None
    )
    value: Relationship = previous or Relationship(
        allocated_id(context, proposal_id, "interaction", operation.local_key),
        operation.name,
        RelationshipKind.INTERACTION,
        DesignReferenceResolver(context).resolve_object(operation.initiator_ref).id,
        DesignReferenceResolver(context).resolve_object(operation.receiver_ref).id,
        provenance,
    )
    interface_id: UUID = (
        bindings[operation.interface_ref]
        if operation.interface_ref in bindings
        else DesignReferenceResolver(context)
        .resolve_object(operation.interface_ref, object_kind=ObjectKind.INTERFACE)
        .id
    )
    return replace(
        value,
        name=operation.name,
        provenance=_merged_provenance(value.provenance, provenance),
        source_id=DesignReferenceResolver(context).resolve_object(operation.initiator_ref).id,
        target_id=DesignReferenceResolver(context).resolve_object(operation.receiver_ref).id,
        semantics=replace(value.semantics, interface_id=interface_id),
        attributes=merged_attributes(value.attributes, {"mode": operation.mode}),
        revision=value.revision + 1 if previous else 1,
    )


def _link_data_flows(
    model: ArchitectureModel,
    context: DesignContext,
    operation: InteractionOperation,
    interaction: Relationship,
) -> ArchitectureModel:
    # Only the call backlink changes. A response keeps its independent data direction
    # and interface semantics; a call interface belongs to the called receiver.
    identifiers: set[UUID] = {
        DesignReferenceResolver(context).resolve_flow(ref).id for ref in operation.flow_refs
    }
    for flow in model.relationships:
        if flow.id in identifiers and flow.semantics.interaction_id != interaction.id:
            model = apply_command(
                model,
                PutRelationship(
                    replace(
                        flow,
                        semantics=replace(flow.semantics, interaction_id=interaction.id),
                        revision=flow.revision + 1,
                    )
                ),
            )
    return model


def interaction_candidate(
    context: DesignContext,
    result: DesignInteractionProposal,
    proposal_id: UUID,
    applicability: ApplicabilityReview | None = None,
) -> tuple[ArchitectureModel, tuple[DesignBinding, ...]]:
    cited: set[str] = {
        citation.ref
        for citation in (
            *result.rationale.evidence,
            *result.alternative.evidence,
            *(citation for operation in result.operations for citation in operation.evidence),
        )
    }
    cited.update(use.source_ref for use in result.exception_uses)
    cited.update(use.rule_ref for use in result.exception_uses)
    provenance: Provenance = cited_provenance(context, result.rationale.statement, cited)
    model: ArchitectureModel = context.model
    bindings: dict[str, UUID]
    subjects: list[SubjectRef]
    model, bindings, subjects = _candidate_interfaces(context, result, proposal_id, provenance)
    call_subjects: list[SubjectRef]
    model, call_subjects = _candidate_calls(
        model, context, result, proposal_id, provenance, bindings
    )
    subjects.extend(call_subjects)
    if applicability is not None:
        if applicability.id in architecture_identifiers(model):
            raise EvidenceValidationFailure("applicability", "generated_identifier_conflict")
        model = replace(
            model,
            checks=(*model.checks, review_subjects_check(context, tuple(subjects), applicability)),
        )
        provenance = replace(
            provenance,
            subject_refs=(
                *provenance.subject_refs,
                SubjectRef(SubjectKind.CHECK, applicability.id),
            ),
        )
    decision: Decision = Decision(
        allocated_id(context, proposal_id, "interaction-decision", "review"),
        result.rationale.statement,
        f"{result.alternative.description}\n{result.alternative.consequences}\n{result.alternative.boundaries}",
        provenance,
        status=DecisionStatus.ACCEPTED,
        requirement_refs=provenance.requirement_refs,
        rule_refs=provenance.rule_refs,
        subject_refs=tuple(subjects),
    )
    return insert_decision(model, decision), tuple(
        DesignBinding(key, identifier) for key, identifier in bindings.items()
    )


def _call_view(
    model: ArchitectureModel, context: DesignContext, proposal_id: UUID
) -> tuple[ArchitectureModel, UUID]:
    selected: View = next(item for item in model.views if item.id == context.view_id)
    interaction_ids: set[UUID] = {
        item.id for item in model.relationships if item.kind == RelationshipKind.INTERACTION
    }
    if any(edge.relationship_id in interaction_ids for edge in selected.edges):
        return model, selected.id
    existing: View | None = next(
        (
            item
            for item in model.views
            if any(edge.relationship_id in interaction_ids for edge in item.edges)
        ),
        None,
    )
    if existing is not None:
        return model, existing.id
    if model.scope is None:
        raise EvidenceValidationFailure("view", "task_scope_missing")
    identifier: UUID = uuid5(proposal_id, "interaction-view/v1")
    if identifier in architecture_identifiers(model):
        raise EvidenceValidationFailure("view", "generated_identifier_conflict")
    view: View = View(
        identifier,
        "A-05 · Взаимодействия",
        selected.folder_id,
        "VIEW-01",
        renderer=RendererProfile(engine="PlantUML", layout="automatic"),
    )
    return apply_command(model, PutView(view)), identifier


def _merged_provenance(previous: Provenance, current: Provenance) -> Provenance:
    return replace(
        current,
        source_ids=tuple(dict.fromkeys((*previous.source_ids, *current.source_ids))),
        basis=tuple(dict.fromkeys((*previous.basis, *current.basis))),
        subject_refs=tuple(dict.fromkeys((*previous.subject_refs, *current.subject_refs))),
        requirement_refs=tuple(
            dict.fromkeys((*previous.requirement_refs, *current.requirement_refs))
        ),
        rule_refs=tuple(dict.fromkeys((*previous.rule_refs, *current.rule_refs))),
        decision_refs=tuple(dict.fromkeys((*previous.decision_refs, *current.decision_refs))),
    )


def _candidate_interfaces(
    context: DesignContext,
    result: DesignInteractionProposal,
    proposal_id: UUID,
    provenance: Provenance,
) -> tuple[ArchitectureModel, dict[str, UUID], list[SubjectRef]]:
    model: ArchitectureModel = context.model
    bindings: dict[str, UUID] = {}
    subjects: list[SubjectRef] = []
    for operation in result.operations:
        if isinstance(operation, InterfaceOperation):
            interface: ArchitectureObject = _proposed_interface(
                context, operation, proposal_id, provenance
            )
            model = invalidate_changes(
                model, replace(model, objects=replace_record(model.objects, interface))
            )
            bindings[operation.local_key] = interface.id
            subjects.append(SubjectRef(SubjectKind.OBJECT, interface.id, interface.revision))
    return model, bindings, subjects


def _candidate_calls(
    model: ArchitectureModel,
    context: DesignContext,
    result: DesignInteractionProposal,
    proposal_id: UUID,
    provenance: Provenance,
    bindings: dict[str, UUID],
) -> tuple[ArchitectureModel, list[SubjectRef]]:
    subjects: list[SubjectRef] = []
    interaction_view_id: UUID | None = None
    for operation in result.operations:
        if isinstance(operation, InteractionOperation):
            if interaction_view_id is None:
                model, interaction_view_id = _call_view(model, context, proposal_id)
            interaction: Relationship = _proposed_interaction(
                context, operation, proposal_id, provenance, bindings
            )
            model = invalidate_changes(
                model,
                replace(model, relationships=replace_record(model.relationships, interaction)),
            )
            model = put_flow_in_views(model, interaction, interaction_view_id, proposal_id)
            model = _link_data_flows(model, context, operation, interaction)
            bindings[operation.local_key] = interaction.id
            subjects.append(
                SubjectRef(SubjectKind.RELATIONSHIP, interaction.id, interaction.revision)
            )
    return model, subjects
