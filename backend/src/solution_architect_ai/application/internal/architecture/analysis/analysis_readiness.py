"""Accepted analysis selection rules; adapters invoke these while holding run locks."""

from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
    CompletedCycle,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.domain.runs import RunStatus


def validate_analysis_selection(
    extraction: ExtractionView, clarification: ClarificationView, command: ImportAnalysis
) -> None:
    if (
        extraction.status != RunStatus.COMPLETED
        or not extraction.coverage.complete
        or not clarification.initialized
        or clarification.resume_pending
    ):
        raise ArchitectureFailure(
            "analysis_version_conflict", "Select a complete, unchanged analysis cycle"
        )
    if (
        clarification.cycle != command.expected_cycle
        or clarification.resume_version != command.expected_resume_version
        or not any(
            cycle.cycle == command.expected_cycle for cycle in clarification.completed_cycles
        )
        or any(question.blocks_completion for question in clarification.questions)
    ):
        raise ArchitectureFailure(
            "analysis_version_conflict", "Select a complete, unchanged analysis cycle"
        )
    validate_completion_records(clarification)


def validate_completion_records(clarification: ClarificationView) -> None:
    completions: tuple[CompletedCycle, ...] = tuple(
        cycle for cycle in clarification.completed_cycles if cycle.cycle == clarification.cycle
    )
    if len(completions) != 1:
        raise ArchitectureFailure(
            "analysis_version_conflict", "Select one unchanged completed cycle"
        )
    completed: CompletedCycle = completions[0]
    if not completion_decisions_match(
        completed, clarification
    ) or not completion_requirements_match(completed, clarification):
        # Legacy completion records do not freeze decision/risk bodies. Refuse a
        # detectable later mutation instead of assigning it the old completed_at.
        raise ArchitectureFailure(
            "analysis_version_conflict",
            "Analysis records changed after the selected cycle completed",
        )


def completion_decisions_match(completed: CompletedCycle, clarification: ClarificationView) -> bool:
    decision_ids: set[UUID] = {decision.decision_id for decision in clarification.decisions}
    if (
        decision_ids != set(completed.decision_ids)
        or len(decision_ids) != len(completed.decision_ids)
        or len(decision_ids) != len(clarification.decisions)
    ):
        return False
    return all(
        decision.created_at <= completed.completed_at
        and (decision.resolved_at is None or decision.resolved_at <= completed.completed_at)
        for decision in clarification.decisions
    )


def completion_requirements_match(
    completed: CompletedCycle, clarification: ClarificationView
) -> bool:
    frozen: dict[UUID, RequirementView] = {
        requirement.id: requirement for requirement in completed.requirements
    }
    current: dict[UUID, RequirementView] = {
        requirement.id: requirement for requirement in clarification.requirements
    }
    return (
        frozen == current
        and len(frozen) == len(completed.requirements)
        and len(current) == len(clarification.requirements)
    )
