from solution_architect_ai.application.internal.context.context_models import ContextPart
from solution_architect_ai.application.internal.models.extraction_output import (
    ExtractedContradiction,
    ExtractedGap,
    ExtractedRequirement,
    RequirementsInventory,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.documents import LocatorKind


def validate_primary_inventory(result: RequirementsInventory, part: ContextPart) -> None:
    available: dict[str, str] = {
        f"f{index}": str(fragment.fragment_id) for index, fragment in enumerate(part.fragments)
    }
    ignored: set[str] = {
        part.resolve_source_label(item.fragment_id) for item in result.non_requirement_fragments
    }
    if not ignored <= set(available.values()):
        raise EvidenceValidationFailure("non_requirement_fragments", "unknown inventory fragment")
    discarded_data: list[str] = [
        f"f{index}"
        for index, fragment in enumerate(part.fragments)
        if str(fragment.fragment_id) in ignored
        and part.owns_source(str(fragment.fragment_id))
        and (
            (
                fragment.locator.kind == LocatorKind.TABLE_CELL
                and "/row/1/" not in fragment.locator.path
            )
            or bool(fragment.table_header)
        )
    ]
    if discarded_data:
        raise EvidenceValidationFailure(
            "non_requirement_fragments", "table data must be cited: " + ",".join(discarded_data)
        )
    statements: tuple[ExtractedRequirement | ExtractedGap | ExtractedContradiction, ...] = (
        *result.requirements,
        *result.gaps,
        *result.contradictions,
    )
    cited: set[str] = {
        part.resolve_source_label(evidence.fragment_id)
        for item in statements
        for evidence in item.evidence
    }
    missing: list[str] = [
        label
        for label, identifier in available.items()
        if part.owns_source(identifier) and identifier not in cited | ignored
    ]
    if missing:
        raise EvidenceValidationFailure(
            "non_requirement_fragments", "uncited primary fragments: " + ",".join(missing)
        )
