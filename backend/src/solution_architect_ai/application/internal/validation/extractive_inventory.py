from itertools import pairwise

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.context.source_selections import (
    source_selection_bindings,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    ExtractedContradiction,
    ExtractedRequirement,
    NonRequirementFragment,
    RequirementsInventory,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ExtractiveInventory,
    SelectedContradiction,
    SelectedRequirement,
)
from solution_architect_ai.application.internal.validation.extraction_inventory import (
    contradicts_parser_heading,
    validate_primary_inventory,
)
from solution_architect_ai.application.internal.validation.source_selection import (
    bind_source_selection,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    SourceInventoryValidationFailure,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.documents import LocatorKind


def bind_inventory(
    selection: ExtractiveInventory,
    part: ContextPart,
    *,
    strict_metadata: bool = True,
    allow_leading_metadata: bool = True,
) -> RequirementsInventory:
    bindings: dict[str, ContextFragment] = source_selection_bindings(part)
    validate_selected_ranges(selection, part, bindings)
    validate_selected_metadata(selection, part, bindings)
    if part.extraction_contract_version == "requirements-8":
        validate_wrapped_statements(selection, bindings)
    if strict_metadata:
        validate_metadata_continuations(
            selection, part, bindings, allow_leading_metadata=allow_leading_metadata
        )
    requirements: list[ExtractedRequirement] = []
    for candidate in selection.requirements:
        evidence: list[Evidence] = bind_source_selection(
            candidate.source_fragment_ids, part, bindings=bindings, coalesce_adjacent=True
        )
        text: str = "\n".join(item.quote for item in evidence)
        requirements.append(
            ExtractedRequirement(
                category=candidate.category,
                original_text=text,
                normalized_text=text,
                evidence=evidence,
            )
        )
    contradictions: list[ExtractedContradiction] = []
    for conflict in selection.contradictions:
        evidence = bind_source_selection(
            conflict.source_fragment_ids, part, bindings=bindings, coalesce_adjacent=True
        )
        contradictions.append(
            ExtractedContradiction(
                description="\n".join(item.quote for item in evidence),
                evidence=evidence,
            )
        )
    result: RequirementsInventory = RequirementsInventory(
        requirements=requirements,
        gaps=[],
        contradictions=contradictions,
        non_requirement_fragments=[
            NonRequirementFragment(
                fragment_id=str(bindings[item.fragment_id].fragment_id),
                kind=item.kind,
                reason=item.reason,
            )
            for item in selection.non_requirement_fragments
        ],
    )
    validate_primary_inventory(result, part)
    return result


def validate_metadata_continuations(
    selection: ExtractiveInventory,
    part: ContextPart,
    bindings: dict[str, ContextFragment],
    *,
    allow_leading_metadata: bool,
) -> None:
    ignored: set[str] = {item.fragment_id for item in selection.non_requirement_fragments}
    administrative: set[str] = {
        item.fragment_id
        for item in selection.non_requirement_fragments
        if item.kind == "author_or_revision"
    }
    leading_metadata: set[str] = {
        alias for alias in administrative if allow_leading_metadata and bindings[alias].offset == 0
    }
    statements: tuple[SelectedRequirement | SelectedContradiction, ...] = (
        *selection.requirements,
        *selection.contradictions,
    )
    cited_fragments: set[str] = {
        str(bindings[identifier].fragment_id)
        for statement in statements
        for identifier in statement.source_fragment_ids
        if identifier in bindings
    }
    invalid: list[str] = [
        alias
        for alias in ignored
        if part.owns_source(str(bindings[alias].fragment_id))
        and str(bindings[alias].fragment_id) not in part.structural_fragment_ids
        and (
            (str(bindings[alias].fragment_id) in cited_fragments and alias not in leading_metadata)
            or (
                bindings[alias].locator.kind.value == "page"
                and bool(bindings[alias].text[:1].isspace())
                and bool(bindings[alias].text.strip())
                and bindings[alias].text.strip()[0].islower()
            )
        )
    ]
    if invalid:
        raise SourceInventoryValidationFailure(
            "metadata cannot discard a rule's continuation: "
            + ", ".join(sorted(invalid))
            + "; cite the complete physical line and adjacent clause, preserving all endings"
        )


def validate_selected_metadata(
    selection: ExtractiveInventory, part: ContextPart, bindings: dict[str, ContextFragment]
) -> None:
    invalid: list[str] = [
        item.fragment_id
        for item in selection.non_requirement_fragments
        if item.kind in {"document_title", "section_heading"}
        and str(bindings[item.fragment_id].fragment_id) not in part.structural_fragment_ids
        and contradicts_parser_heading(bindings[item.fragment_id])
    ]
    if invalid:
        raise SourceInventoryValidationFailure(
            "not source headings: "
            + ", ".join(invalid)
            + "; cite these ranges as requirements unless they are actual author/revision metadata"
        )


def validate_selected_ranges(
    selection: ExtractiveInventory,
    part: ContextPart,
    bindings: dict[str, ContextFragment],
) -> None:
    ignored: set[str] = {item.fragment_id for item in selection.non_requirement_fragments}
    if not ignored <= set(bindings):
        raise SourceInventoryValidationFailure("unknown inventory range")
    statements: tuple[SelectedRequirement | SelectedContradiction, ...] = (
        *selection.requirements,
        *selection.contradictions,
    )
    cited: set[str] = {
        identifier for statement in statements for identifier in statement.source_fragment_ids
    }
    missing: list[str] = [
        alias
        for alias, fragment in bindings.items()
        if part.owns_source(str(fragment.fragment_id)) and alias not in cited | ignored
    ]
    if missing:
        raise SourceInventoryValidationFailure("uncited primary ranges: " + ",".join(missing))


def wraps_line(left: ContextFragment, right: ContextFragment) -> bool:
    if left.fragment_id == right.fragment_id or left.version_id != right.version_id:
        return False
    if left.locator.kind != right.locator.kind or left.table_header or right.table_header:
        return False
    if left.locator.kind == LocatorKind.LINES:
        adjacent: bool = right.locator.start == left.locator.end + 1
    elif left.locator.kind == LocatorKind.PAGE:
        adjacent = left.locator.start == right.locator.start
    else:
        return False
    return (
        adjacent
        and left.locator.section == right.locator.section
        and not left.text.rstrip().endswith((".", "!", "?", ":"))
        and right.text.lstrip()[:1].islower()
    )


def validate_wrapped_statements(
    selection: ExtractiveInventory, bindings: dict[str, ContextFragment]
) -> None:
    """A continuation needs its antecedent in each claim, even if another row covers both."""
    links: list[tuple[str, str]] = [
        (a, b) for (a, left), (b, right) in pairwise(bindings.items()) if wraps_line(left, right)
    ]
    incomplete: set[str] = set()
    for candidate in selection.requirements:
        cited: set[str] = set(candidate.source_fragment_ids)
        for a, b in links:
            if (a in cited) != (b in cited):
                incomplete.add(f"{a}+{b}")
    if incomplete:
        raise SourceInventoryValidationFailure(
            "keep wrapped ranges together in each requirement: " + ", ".join(sorted(incomplete))
        )
