from collections.abc import Sequence

from solution_architect_ai.application.internal.architecture.evidence.references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)


def validate_citations(
    citations: Sequence[DesignCitation],
    references: DesignReferenceResolver,
    field: str,
) -> None:
    seen: set[tuple[str, str]] = set()
    index: int
    citation: DesignCitation
    for index, citation in enumerate(citations):
        binding: DesignAlias = references.resolve_alias(citation.ref)
        if citation.quote not in binding.text:
            raise EvidenceValidationFailure(
                f"{field}.{index}.quote",
                "quote_not_in_referenced_fact",
                rule="quote_not_in_referenced_fact",
                feedback=f"Quote is absent from {binding.alias}.text. Copy exact short substrings from alias text, not the amendment. Recheck every citation.",
            )
        key: tuple[str, str] = citation.ref, citation.quote
        if key in seen:
            raise EvidenceValidationFailure(
                f"{field}.{index}", "duplicate_citation", rule="duplicate_citation"
            )
        seen.add(key)
