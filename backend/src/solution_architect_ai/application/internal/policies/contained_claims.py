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


def join_overlapping_claims(requirements: list[RequirementView]) -> list[RequirementView]:
    """Join only a verified suffix/prefix overlap; never reconstruct a source quote."""
    result: list[RequirementView] = remove_contained_claims(requirements)
    while (joined := join_first_boundary(result)) is not None:
        result = joined
    return result


def join_first_boundary(requirements: list[RequirementView]) -> list[RequirementView] | None:
    for index, left in enumerate(requirements):
        for offset, right in enumerate(requirements[index + 1 :], index + 1):
            merged: RequirementView | None = join_boundary(left=left, right=right) or join_boundary(
                left=right, right=left
            )
            if merged is not None:
                return [
                    merged if position == index else item
                    for position, item in enumerate(requirements)
                    if position != offset
                ]
    return None


def join_boundary(left: RequirementView, right: RequirementView) -> RequirementView | None:
    if left.category != right.category or not all(
        is_verbatim_claim(item) for item in (left, right)
    ):
        return None
    tail: SourceRef = left.sources[-1]
    head: SourceRef = right.sources[0]
    shared: SourceRef | None = (
        tail if source_contains(tail, head) else head if source_contains(head, tail) else None
    )
    if shared is None:
        return None
    sources: list[SourceRef] = [*left.sources[:-1], shared, *right.sources[1:]]
    text: str = "\n".join(source.quote for source in sources)
    return RequirementView(
        id=left.id,
        category=left.category,
        original_text=text,
        normalized_text=text,
        sources=sources,
    )
