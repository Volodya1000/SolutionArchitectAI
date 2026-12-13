from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.context.clarifications.selected_requirement_evidence import (
    source_aliases_for_pins,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.conflict_agent_models import (
    ConflictAssessmentSelection,
)
from solution_architect_ai.application.internal.validation.source_selection import (
    bind_source_selection,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    ConflictAssessmentValidationFailure,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)


def candidate_source_ids(requirement: RequirementView, context: ClarificationContext) -> list[str]:
    return source_aliases_for_pins(
        requirement.sources, context.part.fragments, review_source_bindings(context)
    )


def bind_conflict_selection(
    selection: ConflictAssessmentSelection,
    requirement: RequirementView,
    context: ClarificationContext,
) -> ConflictAssessmentVerdict:
    if selection.status == "confirmed":
        required: set[str] = set(candidate_source_ids(requirement, context))
        if not required or set(selection.evidence_fragment_ids) != required:
            raise ConflictAssessmentValidationFailure(
                "confirmed evidence must cover only the candidate source ranges; another conflict in background context does not confirm this candidate"
            )
    return ConflictAssessmentVerdict(
        status=selection.status,
        reason=selection.reason,
        evidence=bind_source_selection(
            selection.evidence_fragment_ids, context.part, bindings=review_source_bindings(context)
        ),
    )


def validate_conflict_selection(
    selection: ConflictAssessmentSelection,
    requirement: RequirementView,
    context: ClarificationContext,
) -> None:
    bind_conflict_selection(selection, requirement, context)


def validate_bound_conflict_evidence(
    verdict: ConflictAssessmentVerdict,
    sources: list[SourceRef],
    requirement: RequirementView,
    context: ClarificationContext,
) -> None:
    identifiers: list[str] = source_aliases_for_pins(
        sources, context.part.fragments, review_source_bindings(context)
    )
    bound: ConflictAssessmentVerdict = bind_conflict_selection(
        ConflictAssessmentSelection(
            status=verdict.status, reason=verdict.reason, evidence_fragment_ids=identifiers
        ),
        requirement,
        context,
    )
    if verdict.evidence != bound.evidence:
        raise ConflictAssessmentValidationFailure(
            "stored evidence differs from offered source ranges"
        )
