from pathlib import Path
from typing import Final

import pytest
from pydantic import TypeAdapter

from solution_architect_ai.application.internal.context.context_models import (
    ContextPack,
    ContextPolicy,
)
from solution_architect_ai.application.internal.context.extraction.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsInventory,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ExtractiveInventory,
)
from solution_architect_ai.application.internal.policies.extraction_results import (
    final_requirements,
)
from solution_architect_ai.application.internal.validation.extractive_inventory import (
    bind_inventory,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    SourceInventoryValidationFailure,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.context import LangChainTokenCounter

SAVED: Final[Path] = (
    Path(__file__).parents[3]
    / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results/compact-primary-A-a00f45a.json"
)


def saved_record() -> dict[str, object]:
    return TypeAdapter(dict[str, object]).validate_json(SAVED.read_text())


def saved_view() -> ExtractionView:
    run: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(saved_record()["run"])
    return ExtractionView.model_validate(
        {
            key: value
            for key, value in run.items()
            if key in ExtractionView.model_json_schema()["properties"]
        }
    )


def test_saved_A_cannot_discard_continuations_as_metadata_inside_a_required_physical_line() -> None:
    raw: dict[str, object] = saved_record()
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    responses: list[str] = [
        TypeAdapter(str).validate_python(trace["response"])
        for trace in traces
        if trace["schema"] == "ExtractiveInventory"
    ]
    pack: ContextPack = (
        ExtractionContextBuilder(
            LangChainTokenCounter(2, chat_prompt=False), ContextPolicy(12288, 6912, 256)
        )
        .for_prompt_version("extract-14")
        .build((document,), "")
    )
    assert len(pack.parts) == len(responses) == 13
    selected: list[int] = [
        i
        for i, part in enumerate(pack.parts)
        if any(
            fragment.locator.path == "page/1/line/61"
            and part.owns_source(str(fragment.fragment_id))
            for fragment in part.fragments
        )
    ]
    assert len(selected) == 1
    response: ExtractiveInventory = ExtractiveInventory.model_validate_json(responses[selected[0]])
    with pytest.raises(SourceInventoryValidationFailure, match="metadata"):
        bind_inventory(response, pack.parts[selected[0]])


def test_saved_A_overlapping_partial_claims_become_one_complete_authentic_clause() -> None:
    view: ExtractionView = saved_view()
    partials: list[RequirementView] = [view.requirements[15], view.requirements[26]]
    view.contract_version = "requirements-6"
    merged: list[RequirementView] = final_requirements(
        view, [PartResult(part_id="saved", requirements=partials, fragment_ids=[])]
    )
    assert len(merged) == 1
    assert merged[0].original_text == merged[0].normalized_text
    assert merged[0].normalized_text == "\n".join(source.quote for source in merged[0].sources)
    assert merged[0].sources[0] == partials[1].sources[0]
    assert merged[0].sources[-1] == partials[0].sources[-1]
    assert all(
        any(source == pin for original in partials for pin in original.sources)
        for source in merged[0].sources
    )
    view.contract_version = "requirements-5"
    assert (
        final_requirements(
            view, [PartResult(part_id="saved", requirements=partials, fragment_ids=[])]
        )
        == partials
    )


def test_saved_B_leading_revision_metadata_is_not_a_discarded_rule_continuation() -> None:
    raw: dict[str, object] = TypeAdapter(dict[str, object]).validate_json(
        (SAVED.parent / "coherent-primary-B-73a5865.json").read_text()
    )
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    response: ExtractiveInventory = ExtractiveInventory.model_validate_json(
        TypeAdapter(str).validate_python(traces[1]["response"])
    )
    pack: ContextPack = (
        ExtractionContextBuilder(
            LangChainTokenCounter(2, chat_prompt=False), ContextPolicy(12288, 6912, 256)
        )
        .for_prompt_version("extract-15")
        .build((document,), "")
    )
    result: RequirementsInventory = bind_inventory(response, pack.parts[0])
    assert any(item.kind == "author_or_revision" for item in result.non_requirement_fragments)
    assert all("Версия 1.0." not in item.normalized_text for item in result.requirements)
    with pytest.raises(SourceInventoryValidationFailure, match="metadata"):
        bind_inventory(response, pack.parts[0], allow_leading_metadata=False)
