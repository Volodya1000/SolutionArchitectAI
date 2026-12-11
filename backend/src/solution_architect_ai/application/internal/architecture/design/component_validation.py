from solution_architect_ai.application.internal.architecture.design.design_evidence import (
    validate_citations,
)
from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.architecture.design.design_rules import (
    validate_role_assignment,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    CreateInternalComponent,
    DesignCitation,
    DesignProposal,
    ReuseComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    Attribute,
    ObjectKind,
)


def validate_candidates(result: DesignProposal, references: DesignReferenceResolver) -> set[str]:
    candidates: set[str] = set()
    index: int
    candidate: CandidateAssessment
    for index, candidate in enumerate(result.considered_candidates):
        component: ArchitectureObject = references.resolve_object(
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
            references,
            f"result.considered_candidates.{index}.reason.evidence",
        )
    return candidates


def validate_choice(
    result: DesignProposal, references: DesignReferenceResolver, candidates: set[str]
) -> None:
    context: DesignContext = references.context
    if isinstance(result.choice, ReuseComponent):
        _validate_reuse(result, references, candidates)
        return
    choice: CreateInternalComponent = result.choice
    # Mirror the Domain owner invariant before candidate construction for precise correction.
    references.resolve_object(
        choice.owner_ref, field="result.choice.owner_ref", object_kind=ObjectKind.SYSTEM
    )
    if any(str(item.id) == choice.local_key for item in context.model.objects):
        raise EvidenceValidationFailure(
            "result.choice.local_key", "local_key_is_existing_identifier"
        )
    if any(
        _normalized(choice.responsibility) in _documented_responsibilities(item)
        for item in context.model.objects
        if item.kind == ObjectKind.COMPONENT
    ):
        raise EvidenceValidationFailure(
            "result.choice.responsibility", "documented_responsibility_already_exists"
        )


def _validate_reuse(
    result: DesignProposal, references: DesignReferenceResolver, candidates: set[str]
) -> None:
    context: DesignContext = references.context
    if not isinstance(result.choice, ReuseComponent):
        raise EvidenceValidationFailure("result.choice", "expected_reuse_component")
    component: ArchitectureObject = references.resolve_object(
        result.choice.existing_ref, field="result.choice.existing_ref"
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
    facts: tuple[str, ...] = _responsibility_facts(component)
    citations: list[DesignCitation] = [*result.rationale.evidence, *assessment.reason.evidence]
    if not any(
        item.ref == result.choice.existing_ref and any(item.quote in fact for fact in facts)
        for item in citations
    ):
        raise EvidenceValidationFailure(
            "result.choice.existing_ref", "responsibility_fact_not_cited"
        )
    validate_role_assignment(context, component)


def _normalized(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip(".")


def _documented_responsibilities(value: ArchitectureObject) -> set[str]:
    return {_normalized(item) for item in _responsibility_facts(value)}


def _responsibility_facts(value: ArchitectureObject) -> tuple[str, ...]:
    responsibilities: list[str] = list(value.provenance.basis)
    attribute: Attribute
    for attribute in value.attributes:
        if attribute.name in {"responsibility", "responsibilities"}:
            if isinstance(attribute.value, str):
                responsibilities.append(attribute.value)
            elif isinstance(attribute.value, tuple):
                responsibilities.extend(attribute.value)
    return tuple(responsibilities)
