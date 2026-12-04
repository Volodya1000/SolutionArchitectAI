from solution_architect_ai.application.internal.architecture.design_rules import (
    validate_role_assignment,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    CreateInternalComponent,
    DesignCitation,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    Attribute,
    ObjectKind,
)


def resolve_alias(
    context: DesignContext, alias: str, kind: SubjectKind | None = None
) -> DesignAlias:
    value: DesignAlias | None = next(
        (item for item in context.aliases if item.alias == alias), None
    )
    if value is None or (kind is not None and value.ref.kind != kind):
        raise EvidenceValidationFailure("ref", "unknown_or_wrong_kind_ref")
    return value


def resolve_object(
    context: DesignContext,
    alias: str,
    *,
    field: str = "ref",
    object_kind: ObjectKind | None = None,
) -> ArchitectureObject:
    binding: DesignAlias | None = next(
        (item for item in context.aliases if item.alias == alias), None
    )
    expected: str = f"object.{object_kind}" if object_kind is not None else "object"
    if binding is None:
        raise EvidenceValidationFailure(
            field, f"alias={alias} actual=missing expected={expected}; unknown_ref"
        )
    if binding.ref.kind != SubjectKind.OBJECT:
        raise EvidenceValidationFailure(
            field, f"alias={alias} actual={binding.ref.kind} expected={expected}; wrong_kind_ref"
        )
    component: ArchitectureObject | None = next(
        (item for item in context.model.objects if item.id == binding.ref.id), None
    )
    if component is None:
        raise EvidenceValidationFailure(
            field, f"alias={alias} actual=missing_object expected={expected}; unknown_ref"
        )
    if object_kind is not None and component.kind != object_kind:
        raise EvidenceValidationFailure(
            field,
            f"alias={alias} actual=object.{component.kind} expected={expected}; wrong_kind_ref",
        )
    return component


def validate_citations(
    citations: list[DesignCitation],
    context: DesignContext,
    field: str,
) -> None:
    seen: set[tuple[str, str]] = set()
    index: int
    citation: DesignCitation
    for index, citation in enumerate(citations):
        binding: DesignAlias = resolve_alias(context, citation.ref)
        if citation.quote not in binding.text:
            raise EvidenceValidationFailure(
                f"{field}.{index}.quote", "quote_not_in_referenced_fact"
            )
        key: tuple[str, str] = citation.ref, citation.quote
        if key in seen:
            raise EvidenceValidationFailure(f"{field}.{index}", "duplicate_citation")
        seen.add(key)


def validate_design(response: DesignResponse, context: DesignContext) -> None:
    result: DesignProposal | DesignNeedsInput = response.result
    if isinstance(result, DesignNeedsInput):
        validate_citations(result.available_evidence, context, "result.available_evidence")
        return
    selected: DesignAlias = resolve_alias(context, result.requirement_ref, SubjectKind.REQUIREMENT)
    if selected.analysis_ref is not None:
        raise EvidenceValidationFailure(
            "result.requirement_ref", "expected_selected_requirement_record"
        )
    if (selected.ref.id, selected.ref.revision) != (
        context.requirement_ref.id,
        context.requirement_ref.revision,
    ):
        raise EvidenceValidationFailure("result.requirement_ref", "different_selected_requirement")
    validate_citations(result.rationale.evidence, context, "result.rationale.evidence")
    if not any(item.ref == selected.alias for item in result.rationale.evidence):
        raise EvidenceValidationFailure(
            "result.rationale.evidence", "selected_requirement_not_cited"
        )
    validate_citations(result.alternative.evidence, context, "result.alternative.evidence")
    validate_choice(result, context, validate_candidates(result, context))


def validate_candidates(result: DesignProposal, context: DesignContext) -> set[str]:
    candidates: set[str] = set()
    index: int
    candidate: CandidateAssessment
    for index, candidate in enumerate(result.considered_candidates):
        component: ArchitectureObject = resolve_object(
            context,
            candidate.existing_ref,
            field=f"result.considered_candidates.{index}.existing_ref",
        )
        if component.kind != ObjectKind.COMPONENT or candidate.existing_ref in candidates:
            raise EvidenceValidationFailure(
                "result.considered_candidates", "invalid_or_duplicate_candidate"
            )
        candidates.add(candidate.existing_ref)
        validate_citations(
            candidate.reason.evidence,
            context,
            f"result.considered_candidates.{index}.reason.evidence",
        )
    return candidates


def validate_choice(result: DesignProposal, context: DesignContext, candidates: set[str]) -> None:
    if isinstance(result.choice, ReuseComponent):
        validate_reuse(result, context, candidates)
        return
    choice: CreateInternalComponent = result.choice
    # Mirror the Domain owner invariant before candidate construction for precise correction.
    resolve_object(
        context, choice.owner_ref, field="result.choice.owner_ref", object_kind=ObjectKind.SYSTEM
    )
    if any(str(item.id) == choice.local_key for item in context.model.objects):
        raise EvidenceValidationFailure(
            "result.choice.local_key", "local_key_is_existing_identifier"
        )
    if any(
        normalized(choice.responsibility) in documented_responsibilities(item)
        for item in context.model.objects
        if item.kind == ObjectKind.COMPONENT
    ):
        raise EvidenceValidationFailure(
            "result.choice.responsibility", "documented_responsibility_already_exists"
        )


def validate_reuse(result: DesignProposal, context: DesignContext, candidates: set[str]) -> None:
    if not isinstance(result.choice, ReuseComponent):
        raise EvidenceValidationFailure("result.choice", "expected_reuse_component")
    component: ArchitectureObject = resolve_object(
        context, result.choice.existing_ref, field="result.choice.existing_ref"
    )
    if component.kind != ObjectKind.COMPONENT:
        raise EvidenceValidationFailure("result.choice.existing_ref", "expected_component")
    if result.choice.existing_ref not in candidates:
        raise EvidenceValidationFailure(
            "result.considered_candidates", "selected_component_not_considered"
        )
    assessment: CandidateAssessment = next(
        item
        for item in result.considered_candidates
        if item.existing_ref == result.choice.existing_ref
    )
    facts: tuple[str, ...] = responsibility_facts(component)
    citations: list[DesignCitation] = [*result.rationale.evidence, *assessment.reason.evidence]
    if not any(
        item.ref == result.choice.existing_ref and any(item.quote in fact for fact in facts)
        for item in citations
    ):
        raise EvidenceValidationFailure(
            "result.choice.existing_ref", "responsibility_fact_not_cited"
        )
    validate_role_assignment(context, component)


def normalized(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip(".")


def documented_responsibilities(value: ArchitectureObject) -> set[str]:
    return {normalized(item) for item in responsibility_facts(value)}


def responsibility_facts(value: ArchitectureObject) -> tuple[str, ...]:
    responsibilities: list[str] = list(value.provenance.basis)
    attribute: Attribute
    for attribute in value.attributes:
        if attribute.name in {"responsibility", "responsibilities"}:
            if isinstance(attribute.value, str):
                responsibilities.append(attribute.value)
            elif isinstance(attribute.value, tuple):
                responsibilities.extend(attribute.value)
    return tuple(responsibilities)
