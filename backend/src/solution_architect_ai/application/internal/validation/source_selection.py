from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.requirements import EvidenceStatus


def bind_source_selection(
    identifiers: list[str],
    part: ContextPart,
    *,
    bindings: dict[str, ContextFragment] | None = None,
) -> list[Evidence]:
    """Bind exact offered slices in source order; never search for similar text."""
    evidence: list[Evidence] = []
    available: dict[str, ContextFragment] = (
        bindings if bindings is not None else source_selection_bindings(part)
    )
    if not set(identifiers) <= set(available):
        identifier: str = next(item for item in identifiers if item not in available)
        raise EvidenceValidationFailure(
            "source_fragment_ids",
            "unavailable source selection",
            SourceRef(
                file_id=None,
                version_id=None,
                sha256=None,
                fragment_id=identifier,
                locator=None,
                quote="",
                status=EvidenceStatus.UNVERIFIED,
                reason="fragment_not_in_context",
            ),
        )
    for identifier, selected in available.items():
        if identifier not in identifiers:
            continue
        if not selected.text:
            raise EvidenceValidationFailure("source_fragment_ids", "empty source selection")
        for offset in range(0, len(selected.text), 8000):
            item: Evidence = Evidence(
                fragment_id=str(selected.fragment_id), quote=selected.text[offset : offset + 8000]
            )
            if verify_evidence(item, part).status != EvidenceStatus.VERIFIED:
                raise EvidenceValidationFailure("source_fragment_ids", "invalid source selection")
            evidence.append(item)
    return evidence
