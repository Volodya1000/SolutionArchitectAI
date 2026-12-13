from solution_architect_ai.application.internal.context.clarifications.mandatory_conflict_questions import (
    same_source_clause,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSelection,
    ClarificationSet,
    QuestionCandidate,
    QuestionSelection,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.source_selection import (
    bind_source_selection,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.evidence_models import Evidence


def uses_question_selection(context: ClarificationContext) -> bool:
    return (
        context.pipeline_versions is not None
        and context.pipeline_versions.clarification_prompt_version
        in {"clarify-12", "clarify-13", "clarify-14", "clarify-15"}
    )


def bind_question_selection(
    candidate: QuestionSelection,
    context: ClarificationContext,
    *,
    bindings: dict[str, ContextFragment] | None = None,
) -> QuestionCandidate:
    evidence: list[Evidence] = bind_source_selection(
        candidate.subject_fragment_ids, context.part, bindings=bindings
    )
    sources: list[SourceRef] = [verify_evidence(item, context.part) for item in evidence]
    identifiers: list[str] = subject_requirement_ids(sources, context)
    if not identifiers:
        raise EvidenceValidationFailure("requirement_ids", "no requirement owns selected subject")
    return QuestionCandidate(
        gap_key=candidate.gap_key,
        text=candidate.text,
        basis=candidate.basis,
        dependent_decision=candidate.dependent_decision,
        blocking=candidate.blocking,
        requirement_ids=identifiers,
        evidence=evidence,
        changed_basis=candidate.changed_basis,
    )


def subject_requirement_ids(sources: list[SourceRef], context: ClarificationContext) -> list[str]:
    return [
        str(requirement.id)
        for requirement in context.requirements
        if str(requirement.id) in context.requirement_ids
        and any(
            same_source_clause(subject, source) and subject.locator == source.locator
            for subject in sources
            for source in requirement.sources
        )
    ]


def bind_clarification_selection(
    selection: ClarificationSelection, context: ClarificationContext
) -> ClarificationSet:
    return ClarificationSet(
        questions=[bind_question_selection(candidate, context) for candidate in selection.questions]
    )
