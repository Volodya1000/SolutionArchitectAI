from uuid import UUID

from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView


def requirements_with_decisions(
    requirements: list[RequirementView],
    questions: list[ClarificationQuestion],
    decisions: list[DecisionResult],
    *,
    label_provenance: bool = True,
) -> list[RequirementView]:
    revisions: dict[UUID, int] = {question.id: question.revision for question in questions}
    targets: dict[UUID, list[UUID]] = {
        question.id: question.requirement_ids for question in questions
    }
    resolved_targets: set[UUID] = {
        identifier
        for question in questions
        if question.mandatory_conflict is not None and question.mandatory_conflict_resolved
        for identifier in question.requirement_ids
    }
    updated: list[RequirementView] = []
    requirement: RequirementView
    for requirement in requirements:
        additions: list[str] = [
            decision_statement(decision) if label_provenance else decision.text
            for decision in decisions
            if requirement.id in targets.get(decision.question_id, [])
            and decision.resolution != "rejected"
            and decision.question_revision == revisions.get(decision.question_id)
        ]
        updated.append(
            project_requirement(
                requirement,
                additions,
                historical=label_provenance and requirement.id in resolved_targets,
            )
        )
    return updated


def project_requirement(
    requirement: RequirementView, additions: list[str], *, historical: bool
) -> RequirementView:
    if not additions:
        return requirement
    prefix: str = "Исходное требование (до решения архитектора):\n" if historical else ""
    return requirement.model_copy(
        update={
            "normalized_text": prefix + requirement.normalized_text + "\n" + "\n".join(additions)
        }
    )


def decision_statement(decision: DecisionResult) -> str:
    if decision.kind == "answer":
        return "Ответ архитектора: " + decision.text
    label: str = (
        "Допущение подтверждено"
        if decision.resolution == "confirmed"
        else "Допущение (не подтверждено)"
    )
    return label + ": " + decision.text
