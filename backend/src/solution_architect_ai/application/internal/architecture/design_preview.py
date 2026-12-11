from dataclasses import dataclass, replace
from typing import Final, Literal
from uuid import UUID, uuid5

from pydantic import TypeAdapter

from solution_architect_ai.application.internal.architecture.applicability_review import (
    current_review,
    review_check,
)
from solution_architect_ai.application.internal.architecture.data_design import data_candidate
from solution_architect_ai.application.internal.architecture.design_creation_review import (
    creation_review_issue,
)
from solution_architect_ai.application.internal.architecture.design_decisions import (
    assignment_decisions,
)
from solution_architect_ai.application.internal.architecture.design_provenance import (
    cited_provenance,
)
from solution_architect_ai.application.internal.architecture.design_readiness import (
    readiness_issues,
)
from solution_architect_ai.application.internal.architecture.design_rules import (
    DesignRuleFailure,
    responsibility_role,
)
from solution_architect_ai.application.internal.architecture.design_serialization import (
    canonical_payload,
    digest_text,
    model_payload,
    model_records,
)
from solution_architect_ai.application.internal.architecture.design_validation import (
    resolve_object,
    validate_design,
)
from solution_architect_ai.application.internal.architecture.interaction_consistency import (
    interaction_link_issues,
)
from solution_architect_ai.application.internal.architecture.interaction_design import (
    interaction_candidate,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CreateInternalComponent,
    DesignDataProposal,
    DesignInteractionProposal,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignBinding,
    DesignDelta,
    DesignPrecondition,
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.commands import PutObject, PutView
from solution_architect_ai.domain.architecture.common import (
    Provenance,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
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
    object_usages,
)
from solution_architect_ai.domain.architecture.validation import validate_model


@dataclass(frozen=True)
class DesignReviewPayload:
    version: Literal["design-review-core-1"]
    proposal_id: UUID
    workspace_id: UUID
    input_digest: str
    candidate_digest: str
    diff: tuple[DesignDelta, ...]


REVIEW_ADAPTER: Final[TypeAdapter[DesignReviewPayload]] = TypeAdapter(DesignReviewPayload)


def preview(
    context: DesignContext,
    response: DesignResponse,
    proposal_id: UUID,
    codec: ArchitectureCodec,
    *,
    applicability: ApplicabilityReview | None = None,
) -> DesignPreview:
    result: DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignPreview = (
        checked_proposal(context, response)
    )
    if isinstance(result, DesignPreview):
        return result
    if applicability is not None and not current_review(
        context, response, proposal_id, applicability
    ):
        return DesignPreview(
            DesignPreviewStatus.NEEDS_INPUT,
            diagnostics=(
                ValidationIssue(
                    "applicability_review_stale",
                    proposal_id,
                    "applicability",
                    "Контекст, выбранное решение или полный каталог изменились. Нужна новая проверка применимости.",
                ),
            ),
        )
    if isinstance(result, DesignDataProposal | DesignInteractionProposal):
        return preview_data(context, result, proposal_id, codec, applicability)
    if context.model.scope is None:
        raise ValueError("A checked proposal requires a task scope")
    decision_id: UUID = uuid5(
        context.model.scope.task_id, f"component-responsibility/v1/{context.requirement_ref.id}"
    )
    component: ArchitectureObject = chosen_component(context, result, proposal_id)
    stopped: DesignPreview | None = assignment_review(
        context, result, component, decision_id, codec
    )
    if stopped is not None:
        return stopped
    assignment_issues: tuple[ValidationIssue, ...] = readiness_issues(
        context, result, applicability
    )
    if assignment_issues:
        return DesignPreview(DesignPreviewStatus.NEEDS_INPUT, diagnostics=assignment_issues)
    return assignment_candidate(context, result, proposal_id, codec, applicability)


def preview_data(
    context: DesignContext,
    result: DesignDataProposal | DesignInteractionProposal,
    proposal_id: UUID,
    codec: ArchitectureCodec,
    applicability: ApplicabilityReview | None,
) -> DesignPreview:
    issues: tuple[ValidationIssue, ...] = readiness_issues(context, result, applicability)
    if issues:
        return DesignPreview(DesignPreviewStatus.NEEDS_INPUT, diagnostics=issues)
    try:
        candidate, bindings = (
            interaction_candidate(context, result, proposal_id, applicability)
            if isinstance(result, DesignInteractionProposal)
            else data_candidate(context, result, proposal_id, applicability)
        )
    except EvidenceValidationFailure as error:
        return DesignPreview(
            DesignPreviewStatus.INVALID,
            diagnostics=(
                ValidationIssue("design_reference_invalid", None, error.field_path, error.reason),
            ),
        )
    return describe_candidate(context, candidate, proposal_id, codec, bindings)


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
    collision: UUID | None = allocated_collision(context, result, component, decision_id)
    if collision is not None:
        return identifier_conflict(collision)
    candidate: ArchitectureModel = context.model
    bindings: tuple[DesignBinding, ...] = ()
    if isinstance(result.choice, CreateInternalComponent):
        candidate = apply_command(candidate, PutObject(component))
        bindings = (DesignBinding(result.choice.local_key, component.id),)
    decision: Decision = build_decision(context, result, component, decision_id)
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
    viewed: ArchitectureModel | DesignPreview = add_component_to_view(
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


def add_component_to_view(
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


def assignment_review(
    context: DesignContext,
    result: DesignProposal,
    component: ArchitectureObject,
    decision_id: UUID,
    codec: ArchitectureCodec,
) -> DesignPreview | None:
    related: tuple[Decision, ...] = assignment_decisions(context)
    existing: Decision | None = next(
        (item for item in context.model.decisions if item.id == decision_id), None
    )
    if existing is not None and len(related) <= 1:
        return existing_assignment(context, existing, component, codec)
    if related:
        return checked_existing_assignments(context, related, component, codec)
    if isinstance(result.choice, CreateInternalComponent):
        issue: ValidationIssue | None = creation_review_issue(context)
        if issue is not None:
            return DesignPreview(DesignPreviewStatus.NEEDS_INPUT, diagnostics=(issue,))
    return None


def checked_proposal(
    context: DesignContext,
    response: DesignResponse,
) -> DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignPreview:
    try:
        validate_design(response, context)
    except DesignRuleFailure as error:
        return DesignPreview(DesignPreviewStatus.INVALID, diagnostics=(error.issue,))
    except EvidenceValidationFailure as error:
        return DesignPreview(
            DesignPreviewStatus.INVALID,
            diagnostics=(
                ValidationIssue("design_reference_invalid", None, error.field_path, error.reason),
            ),
        )
    if isinstance(response.result, DesignNeedsInput):
        return DesignPreview(DesignPreviewStatus.NEEDS_INPUT)
    if context.model.scope is None:
        return DesignPreview(
            DesignPreviewStatus.INVALID,
            diagnostics=(
                ValidationIssue(
                    "task_scope_required",
                    None,
                    "scope",
                    "Assignment identity requires the server task scope",
                ),
            ),
        )
    return response.result


def identifier_conflict(identifier: UUID) -> DesignPreview:
    return DesignPreview(
        DesignPreviewStatus.CONFLICT,
        diagnostics=(
            ValidationIssue(
                "generated_identifier_conflict",
                identifier,
                "id",
                "A preallocated identity is already present; no existing record can be replaced",
            ),
        ),
    )


def allocated_collision(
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
        return resolve_object(context, result.choice.existing_ref)
    choice: CreateInternalComponent = result.choice
    role: str | None = responsibility_role(context)
    attributes: tuple[Attribute, ...] = (Attribute("responsibility", choice.responsibility),)
    if role is not None:
        attributes = (*attributes, Attribute("role", role))
    return ArchitectureObject(
        uuid5(proposal_id, f"component/v1/{choice.local_key}"),
        choice.name,
        ObjectKind.COMPONENT,
        ai_provenance(context, result),
        attributes=attributes,
        owner_id=resolve_object(context, choice.owner_ref).id,
    )


def ai_provenance(context: DesignContext, result: DesignProposal) -> Provenance:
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


def build_decision(
    context: DesignContext,
    result: DesignProposal,
    component: ArchitectureObject,
    decision_id: UUID,
) -> Decision:
    provenance: Provenance = ai_provenance(context, result)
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
    requirement_text: str = next(
        item.normalized_text
        for item in context.model.requirements
        if item.id == context.requirement_ref.id
    )
    return (
        f"Component [{component.id}] is responsible for requirement "
        f"[{context.requirement_ref.id}] revision {context.requirement_ref.revision}: {requirement_text}"
    )


def existing_assignment(
    context: DesignContext,
    existing: Decision,
    component: ArchitectureObject,
    codec: ArchitectureCodec,
) -> DesignPreview:
    if (
        existing.status == DecisionStatus.ACCEPTED
        and existing.requirement_refs == (context.requirement_ref,)
        and existing.subject_refs
        == (SubjectRef(SubjectKind.OBJECT, component.id, component.revision),)
        and existing.proposal.startswith(assignment_statement(context, component) + "\n")
        and existing.alternative.strip()
    ):
        return DesignPreview(
            DesignPreviewStatus.ALREADY_ACCOUNTED,
            candidate=context.model,
            candidate_digest=digest_text(codec.encode(context.model)),
        )
    return DesignPreview(
        DesignPreviewStatus.CONFLICT,
        diagnostics=(
            ValidationIssue(
                "assignment_conflict",
                existing.id,
                "decisions",
                "The assignment key is occupied by another revision, component or decision state; review is required",
            ),
        ),
    )


def checked_existing_assignments(
    context: DesignContext,
    decisions: tuple[Decision, ...],
    component: ArchitectureObject,
    codec: ArchitectureCodec,
) -> DesignPreview:
    same: bool = all(
        context.requirement_ref in decision.requirement_refs
        and decision.subject_refs
        == (SubjectRef(SubjectKind.OBJECT, component.id, component.revision),)
        for decision in decisions
    )
    diagnostics: tuple[ValidationIssue, ...] = tuple(
        ValidationIssue(
            "accepted_assignment_preserved" if same else "accepted_assignment_review_required",
            decision.id,
            "decisions",
            f"Решение {decision.id} revision {decision.revision} уже принято. "
            "Новое назначение не создаётся; изменение или уточнение области требует обсуждения и отдельного пересмотра.",
        )
        for decision in decisions
    )
    return DesignPreview(
        DesignPreviewStatus.ALREADY_ACCOUNTED if same else DesignPreviewStatus.NEEDS_INPUT,
        candidate=context.model if same else None,
        candidate_digest=digest_text(codec.encode(context.model)) if same else None,
        diagnostics=diagnostics,
    )


def full_diff(base: ArchitectureModel, candidate: ArchitectureModel) -> tuple[DesignDelta, ...]:
    before: dict[str, str] = model_records(model_payload(base))
    after: dict[str, str] = model_records(model_payload(candidate))
    return tuple(
        DesignDelta(path, before.get(path), after.get(path))
        for path in sorted(before.keys() | after.keys())
        if before.get(path) != after.get(path)
    )


def describe_candidate(
    context: DesignContext,
    candidate: ArchitectureModel,
    proposal_id: UUID,
    codec: ArchitectureCodec,
    bindings: tuple[DesignBinding, ...],
) -> DesignPreview:
    validation: ValidationResult = validate_model(candidate)
    validation = ValidationResult(
        (*validation.issues, *interaction_link_issues(context.model, candidate))
    )
    diff: tuple[DesignDelta, ...] = full_diff(context.model, candidate)
    candidate_digest: str = digest_text(codec.encode(candidate))
    expected_old: tuple[DesignPrecondition, ...] = preconditions(context, diff)
    review_payload: DesignReviewPayload = DesignReviewPayload(
        "design-review-core-1",
        proposal_id,
        context.model.workspace_id,
        context.input_digest,
        candidate_digest,
        diff,
    )
    changed: tuple[UUID, ...] = changed_ids(diff)
    subjects: set[UUID] = {
        ref.id
        for decision in candidate.decisions
        if decision.id in changed
        for ref in decision.subject_refs
    }
    usages: set[UUID] = {
        usage
        for identifier in {*changed, *subjects}
        for model in (context.model, candidate)
        for usage in object_usages(model, identifier)
    }
    view_ids: set[UUID] = {
        view.id
        for model in (context.model, candidate)
        for view in model.views
        if view.id in {*changed, *usages}
    }
    status: DesignPreviewStatus = (
        DesignPreviewStatus.READY if validation.valid else DesignPreviewStatus.INVALID
    )
    return DesignPreview(
        status,
        candidate,
        candidate_digest,
        digest_text(canonical_payload(review_payload, REVIEW_ADAPTER)),
        diff,
        expected_old,
        bindings,
        validation.issues,
        tuple(sorted(set(changed) | subjects | usages, key=str)),
        tuple(sorted(view_ids, key=str)),
    )


def changed_ids(diff: tuple[DesignDelta, ...]) -> tuple[UUID, ...]:
    return tuple(
        UUID(item.path.split("/")[1].removesuffix(".json")) for item in diff if "/" in item.path
    )


def preconditions(
    context: DesignContext, diff: tuple[DesignDelta, ...]
) -> tuple[DesignPrecondition, ...]:
    records: dict[str, str] = model_records(model_payload(context.model))
    paths: set[str] = records.keys() | {item.path for item in diff}
    return tuple(
        DesignPrecondition(
            path, records.get(path), digest_text(records[path]) if path in records else None
        )
        for path in sorted(paths)
    )
