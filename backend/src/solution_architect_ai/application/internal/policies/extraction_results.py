from solution_architect_ai.application.internal.policies.contained_claims import (
    join_overlapping_claims,
    remove_contained_claims,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.requirements import CoverageWarning
from solution_architect_ai.domain.runs import RunStatus


def merge_extraction_results(parts: list[PartResult]) -> list[RequirementView]:
    seen: set[str] = set()
    merged: list[RequirementView] = []
    part: PartResult
    requirement: RequirementView
    for part in parts:
        for requirement in part.requirements:
            identity: str = requirement.model_dump_json(exclude={"id"})
            if identity not in seen:
                seen.add(identity)
                merged.append(requirement)
    return merged


def completed_extraction(
    view: ExtractionView, parts: list[PartResult], elapsed: float, *, finalize: bool
) -> ExtractionView:
    """Build the application result after the adapter checks the locked run state."""
    result: ExtractionView = view.model_copy(deep=True)
    result.requirements = final_requirements(view, parts)
    result.candidates_saved = True
    result.status = RunStatus.COMPLETED if finalize else RunStatus.RUNNING
    result.coverage.processed_fragments = result.coverage.total_fragments
    result.coverage.complete = all(
        item == CoverageWarning.CROSS_PART_REVIEW.value for item in result.coverage.warnings
    )
    result.elapsed_seconds = elapsed
    return result


def final_requirements(view: ExtractionView, parts: list[PartResult]) -> list[RequirementView]:
    requirements: list[RequirementView] = merge_extraction_results(parts)
    if view.contract_version in {"requirements-6", "requirements-7", "requirements-8"}:
        return join_overlapping_claims(requirements)
    return (
        remove_contained_claims(requirements)
        if view.contract_version == "requirements-5"
        else requirements
    )
