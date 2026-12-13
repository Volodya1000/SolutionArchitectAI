import re

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    ExtractedContradiction,
    ExtractedGap,
    ExtractedRequirement,
    RequirementsInventory,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    SourceInventoryValidationFailure,
)
from solution_architect_ai.domain.documents import LocatorKind


def contradicts_parser_heading(fragment: ContextFragment) -> bool:
    section: str = fragment.locator.section
    if not section or fragment.locator.kind not in {LocatorKind.LINES, LocatorKind.PARAGRAPH}:
        return False
    return fragment.text.strip() != section and not re.fullmatch(
        r"#{1,6}\s+" + re.escape(section) + r"(?:\s+#+)?", fragment.text.strip()
    )


def validate_administrative_headings(result: RequirementsInventory, part: ContextPart) -> None:
    headings: set[str] = {
        part.resolve_source_label(item.fragment_id)
        for item in result.non_requirement_fragments
        if item.kind == "section_heading"
    }
    index: int
    fragment: ContextFragment
    for index, fragment in enumerate(part.fragments):
        if (
            str(fragment.fragment_id) in headings
            and str(fragment.fragment_id) not in part.structural_fragment_ids
            and contradicts_parser_heading(fragment)
        ):
            raise SourceInventoryValidationFailure(f"not a source heading: f{index}")


def validate_primary_inventory(result: RequirementsInventory, part: ContextPart) -> None:
    validate_administrative_headings(result, part)
    available: dict[str, str] = {
        f"f{index}": str(fragment.fragment_id) for index, fragment in enumerate(part.fragments)
    }
    ignored: set[str] = {
        part.resolve_source_label(item.fragment_id) for item in result.non_requirement_fragments
    }
    if not ignored <= set(available.values()):
        raise SourceInventoryValidationFailure("unknown inventory fragment")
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
        raise SourceInventoryValidationFailure(
            "table data must be cited: " + ",".join(discarded_data)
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
        raise SourceInventoryValidationFailure("uncited primary fragments: " + ",".join(missing))
