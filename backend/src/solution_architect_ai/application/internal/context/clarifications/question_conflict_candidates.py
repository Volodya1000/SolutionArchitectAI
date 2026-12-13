from dataclasses import dataclass
from uuid import UUID

from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


@dataclass(frozen=True)
class QuestionConflictCandidate:
    requirement: RequirementView
    question: ClarificationQuestion


def question_conflict_candidates(
    context: ClarificationContext,
    questions: list[ClarificationQuestion],
    established: set[UUID],
    *,
    disputed: frozenset[UUID] = frozenset(),
) -> list[QuestionConflictCandidate]:
    result: list[QuestionConflictCandidate] = []
    seen: set[tuple[str, ...]] = set()
    for question in questions:
        if question.id not in disputed:
            continue
        linked: list[RequirementView] = [
            item
            for item in context.requirements
            if item.id in question.requirement_ids and item.id not in established
        ]
        sources: tuple[str, ...] = tuple(
            sorted(source.model_dump_json() for source in question.sources)
        )
        if (
            question.status != "open"
            or not linked
            or len(sources) < 2
            or sources in seen
            or any(source.status != EvidenceStatus.VERIFIED for source in question.sources)
        ):
            continue
        seen.add(sources)
        text: str = "\n".join(source.quote for source in question.sources)
        result.append(
            QuestionConflictCandidate(
                RequirementView(
                    id=linked[0].id,
                    category=RequirementCategory.CONTRADICTION,
                    original_text=text,
                    normalized_text=text,
                    sources=question.sources,
                ),
                question,
            )
        )
    return result
