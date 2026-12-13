from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


def remove_contained_claims(requirements: list[RequirementView]) -> list[RequirementView]:
    """Drop verbatim prefixes already retained with their complete source clause."""
    authentic: list[RequirementView] = [item for item in requirements if is_verbatim_claim(item)]
    return [
        item
        for item in requirements
        if not (
            is_verbatim_claim(item)
            and any(
                sum(len(source.quote) for source in other.sources)
                > sum(len(source.quote) for source in item.sources)
                and all(
                    any(source_contains(parent, source) for parent in other.sources)
                    for source in item.sources
                )
                for other in authentic
            )
        )
    ]


def is_verbatim_claim(requirement: RequirementView) -> bool:
    return (
        requirement.category not in {RequirementCategory.GAP, RequirementCategory.CONTRADICTION}
        and bool(requirement.sources)
        and requirement.normalized_text
        == requirement.original_text
        == "\n".join(source.quote for source in requirement.sources)
        and all(source.status == EvidenceStatus.VERIFIED for source in requirement.sources)
    )


def source_contains(parent: SourceRef, source: SourceRef) -> bool:
    return (
        parent.file_id,
        parent.version_id,
        parent.sha256,
        parent.fragment_id,
        parent.locator,
    ) == (
        source.file_id,
        source.version_id,
        source.sha256,
        source.fragment_id,
        source.locator,
    ) and source.quote in parent.quote
