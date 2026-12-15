from uuid import UUID, uuid4

from solution_architect_ai.application.internal.context.clarifications.clarification_history_matcher import (
    ClarificationHistoryMatcher,
)
from solution_architect_ai.application.internal.context.clarifications.mandatory_conflict_questions import (
    linked_source_rules,
)
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    humanize_source_labels,
)
from solution_architect_ai.application.internal.context.source_fingerprints import (
    has_changed_clarification_basis,
    requirement_basis_fingerprint,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    QuestionCandidate,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.prompts.revisions import (
    ReviewOutput,
    review_contract,
)
from solution_architect_ai.application.internal.validation.clarification_validation import (
    resolve_evidence,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


def canonical_gap_key(
    value: str, sources: list[SourceRef], history: tuple[ClarificationQuestion, ...]
) -> str:
    key: str = ":".join(value.casefold().split())
    if any(question.gap_key == key for question in history):
        return key
    scope: str = ",".join(
        sorted({str(source.file_id) for source in sources if source.file_id is not None})
    )
    return key if key.startswith(f"{scope}:") else f"{scope}:{key}"


def build_question(
    candidate: QuestionCandidate,
    context: ClarificationContext,
    existing: dict[str, ClarificationQuestion],
    matcher: ClarificationHistoryMatcher,
) -> ClarificationQuestion:
    sources: list[SourceRef] = [
        verify_evidence(resolve_evidence(evidence, context), context.part)
        for evidence in candidate.evidence
    ]
    key: str = canonical_gap_key(candidate.gap_key, sources, context.history)
    previous: ClarificationQuestion | None = existing.get(key)
    if previous is not None:
        previous = matcher.rebind(previous) or previous
    remainder: ClarificationQuestion | None = preserved_remainder(previous)
    if remainder is not None:
        return remainder
    identifiers: list[UUID] = [
        UUID(context.requirement_aliases.get(identifier, identifier))
        for identifier in candidate.requirement_ids
    ]
    question: ClarificationQuestion = ClarificationQuestion(
        id=previous.id if previous else uuid4(),
        gap_key=key,
        parent_question_id=previous.parent_question_id if previous else None,
        text=humanize_source_labels(candidate.text, context),
        basis=humanize_source_labels(candidate.basis, context),
        dependent_decision=humanize_source_labels(candidate.dependent_decision, context),
        blocking=candidate.blocking,
        requirement_ids=identifiers,
        sources=sources,
        source_fingerprints={
            source.fragment_id: matcher.source_fingerprints[source.fragment_id]
            for source in sources
        },
        requirement_fingerprints={
            UUID(
                context.requirement_aliases.get(identifier, identifier)
            ): matcher.requirement_fingerprints[
                UUID(context.requirement_aliases.get(identifier, identifier))
            ]
            for identifier in candidate.requirement_ids
        },
        requirement_basis_fingerprints={
            requirement.id: requirement_basis_fingerprint(requirement)
            for requirement in context.requirements
            if str(requirement.id)
            in {
                context.requirement_aliases.get(identifier, identifier)
                for identifier in candidate.requirement_ids
            }
        },
    )
    if previous is None:
        return question
    if previous.mandatory_conflict is not None and (
        review_contract(context.pipeline_versions).output != ReviewOutput.VERDICT
    ):
        question.requirement_ids = linked_source_rules(question, list(context.requirements))
        question.requirement_fingerprints = {
            identifier: matcher.requirement_fingerprints[identifier]
            for identifier in question.requirement_ids
        }
        question.requirement_basis_fingerprints = {
            item.id: requirement_basis_fingerprint(item)
            for item in context.requirements
            if item.id in question.requirement_ids
        }
    if (
        previous.mandatory_conflict is not None
        and previous.sources
        and {
            (source.file_id, source.version_id, source.sha256, source.fragment_id)
            for source in previous.sources
        }
        <= {
            (source.file_id, source.version_id, source.sha256, source.fragment_id)
            for source in question.sources
        }
    ):
        question.mandatory_conflict = previous.mandatory_conflict
    question.revision, question.status = previous.revision, previous.status
    if has_changed_clarification_basis(previous, question):
        question.previous_basis, question.status = previous.basis, "open"
        question.previous_sources = previous.sources
    return question


def preserved_remainder(question: ClarificationQuestion | None) -> ClarificationQuestion | None:
    if (
        question is not None
        and question.parent_question_id is not None
        and question.status == "open"
    ):
        return question
    return None
