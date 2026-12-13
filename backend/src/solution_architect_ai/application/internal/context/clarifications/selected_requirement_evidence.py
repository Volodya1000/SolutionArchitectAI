from solution_architect_ai.application.internal.context.clarifications.clarification_sources import (
    source_pins_match,
)
from solution_architect_ai.application.internal.context.context_models import ContextFragment
from solution_architect_ai.application.internal.models.clarification_context_models import (
    RequirementEvidenceContext,
)
from solution_architect_ai.application.internal.policies.contained_claims import is_verbatim_claim
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.domain.requirements import EvidenceStatus


def project_selected_evidence(
    source: SourceRef,
    fragments: tuple[ContextFragment, ...],
    selections: dict[str, ContextFragment],
) -> list[RequirementEvidenceContext] | None:
    """Project an authentic contiguous pin into offered ranges; never repair a quote."""
    if (
        source.status != EvidenceStatus.VERIFIED
        or not source.quote
        or any(
            source_pins_match(source, fragment) and source.quote in fragment.text
            for fragment in selections.values()
        )
    ):
        return None
    parent: ContextFragment | None = next(
        (
            fragment
            for fragment in fragments
            if source_pins_match(source, fragment) and source.quote in fragment.text
        ),
        None,
    )
    if parent is None:
        return None
    start: int = parent.offset + parent.text.index(source.quote)
    end: int = start + len(source.quote)
    return [
        RequirementEvidenceContext(
            fragment_id=alias,
            candidate_quote=fragment.text[
                max(start - fragment.offset, 0) : min(end - fragment.offset, len(fragment.text))
            ],
            status=source.status,
            reason=source.reason,
            source_available=True,
        )
        for alias, fragment in selections.items()
        if source_pins_match(source, fragment)
        and fragment.offset < end
        and fragment.offset + len(fragment.text) > start
    ]


def source_aliases_for_pins(
    sources: list[SourceRef],
    fragments: tuple[ContextFragment, ...],
    selections: dict[str, ContextFragment],
) -> list[str]:
    aliases: list[str] = []
    for source in sources:
        projected: list[RequirementEvidenceContext] | None = project_selected_evidence(
            source, fragments, selections
        )
        if projected is not None:
            aliases.extend(item.fragment_id for item in projected)
        elif source.status == EvidenceStatus.VERIFIED:
            aliases.extend(
                alias
                for alias, fragment in selections.items()
                if source_pins_match(source, fragment) and source.quote in fragment.text
            )
    return list(dict.fromkeys(aliases))


def has_complete_verbatim_context(
    requirement: RequirementView, evidence: list[RequirementEvidenceContext]
) -> bool:
    return (
        is_verbatim_claim(requirement)
        and bool(evidence)
        and all(
            item.status == EvidenceStatus.VERIFIED and item.source_available for item in evidence
        )
    )
