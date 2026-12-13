from dataclasses import dataclass
from uuid import UUID, uuid4

from pydantic import TypeAdapter, ValidationError

from solution_architect_ai.application.internal.context.clarifications.clarification_question_merge import (
    merge_sources,
)
from solution_architect_ai.application.internal.context.clarifications.source_labels import (
    source_location,
)
from solution_architect_ai.application.internal.context.source_fingerprints import (
    requirement_basis_fingerprint,
    requirement_fingerprint,
)
from solution_architect_ai.application.models.inbound.chat_dto import Text
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.inbound.conflict_assessment_models import (
    ConflictAssessment,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.domain.requirements import EvidenceStatus


@dataclass(frozen=True)
class ConflictQuestionPolicy:
    text_limit: int = 16000
    require_complete_basis: bool = False
    source_choice: bool = False


def same_source_clause(left: SourceRef, right: SourceRef) -> bool:
    return (
        left.status == right.status == EvidenceStatus.VERIFIED
        and left.version_id is not None
        and (left.file_id, left.version_id, left.sha256, left.fragment_id)
        == (right.file_id, right.version_id, right.sha256, right.fragment_id)
        and bool(left.quote and right.quote)
        and (left.quote in right.quote or right.quote in left.quote)
    )


def source_grounded_question_text(question: ClarificationQuestion, maximum_characters: int) -> str:
    quotes: list[str] = list(
        dict.fromkeys(
            f"{source_location(source.locator)}: «{source.quote}»"
            if source.locator
            else f"«{source.quote}»"
            for source in question.sources
            if source.status == EvidenceStatus.VERIFIED
        )
    )
    if len(quotes) < 2:
        return question.text
    text: str = question.text + "\n" + "\n".join(quotes)
    if len(text) > maximum_characters:
        return question.text
    try:
        return TypeAdapter(Text).validate_python(text)
    except ValidationError:
        # Never truncate a clause to fit the question field; full sources remain separate.
        return question.text


def linked_source_rules(
    question: ClarificationQuestion, requirements: list[RequirementView]
) -> list[UUID]:
    return list(
        dict.fromkeys(
            [
                *question.requirement_ids,
                *(
                    requirement.id
                    for requirement in requirements
                    if any(
                        same_source_clause(source, basis)
                        for source in requirement.sources
                        for basis in question.sources
                    )
                ),
            ]
        )
    )


def uncovered_conflicts(
    assessments: list[ConflictAssessment], questions: list[ClarificationQuestion]
) -> list[ConflictAssessment]:

    covered: set[UUID] = {
        identifier
        for question in questions
        if question.mandatory_conflict is not None
        for identifier in question.requirement_ids
    }

    return [
        item
        for item in assessments
        if item.status == "confirmed" and item.requirement_id not in covered
    ]


def mandatory_conflict_question(
    requirement: RequirementView, assessment: ConflictAssessment, *, source_choice: bool = False
) -> ClarificationQuestion:

    return ClarificationQuestion(
        id=uuid4(),
        gap_key=f"mandatory-conflict:{requirement_fingerprint(requirement)}",
        text="Какое из противоречащих исходных условий нужно применять?"
        if source_choice
        else "Как устранить противоречие обязательному правилу?",
        basis=assessment.reason,
        dependent_decision="Результат, зависящий от обязательного правила",
        blocking=True,
        requirement_ids=[requirement.id],
        sources=assessment.sources or requirement.sources,
        mandatory_conflict=assessment.reason,
    )


def bind_confirmed_conflicts(
    requirements: list[RequirementView],
    questions: list[ClarificationQuestion],
    assessments: list[ConflictAssessment],
    *,
    link_source_rules: bool = True,
    source_fingerprints: dict[str, str] | None = None,
    question_policy: ConflictQuestionPolicy = ConflictQuestionPolicy(),
) -> list[ClarificationQuestion]:

    result: list[ClarificationQuestion] = [item.model_copy(deep=True) for item in questions]

    assessment: ConflictAssessment

    for assessment in uncovered_conflicts(assessments, result):
        requirement: RequirementView = next(
            item for item in requirements if item.id == assessment.requirement_id
        )

        question: ClarificationQuestion | None = next(
            (
                item
                for item in result
                if item.status == "open"
                and requirement.id in item.requirement_ids
                and (
                    not question_policy.require_complete_basis
                    or all(
                        any(same_source_clause(source, basis) for source in item.sources)
                        for basis in assessment.sources
                    )
                )
            ),
            None,
        )

        if question is None:
            question = mandatory_conflict_question(
                requirement, assessment, source_choice=question_policy.source_choice
            )
            result.append(question)

        else:
            question.mandatory_conflict = assessment.reason

            question.blocking = True

            question.sources = merge_sources([*question.sources, *assessment.sources])

        if link_source_rules:
            question.text = source_grounded_question_text(question, question_policy.text_limit)
            question.requirement_ids = linked_source_rules(question, requirements)
            question.requirement_fingerprints = {
                item.id: requirement_fingerprint(item)
                for item in requirements
                if item.id in question.requirement_ids
            }
            question.requirement_basis_fingerprints = {
                item.id: requirement_basis_fingerprint(item)
                for item in requirements
                if item.id in question.requirement_ids
            }
            if source_fingerprints is not None:
                question.source_fingerprints = {
                    source.fragment_id: source_fingerprints[source.fragment_id]
                    for source in question.sources
                    if source.fragment_id in source_fingerprints
                }

    return result
