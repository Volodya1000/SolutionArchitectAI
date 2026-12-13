import json
from dataclasses import replace
from pathlib import Path
from typing import Final

import pytest
from pydantic import TypeAdapter

from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextPack,
    ContextPart,
    ContextPolicy,
)
from solution_architect_ai.application.internal.context.extraction.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.extractive_inventory import (
    ExtractiveInventory,
)
from solution_architect_ai.application.internal.validation.extractive_inventory import (
    bind_inventory,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    SourceInventoryValidationFailure,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.context import LangChainTokenCounter

SAVED: Final[Path] = (
    Path(__file__).parents[3]
    / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results/checked-primary-B-193ead7.json"
)


def test_saved_B_reports_all_false_metadata_with_the_exact_offered_range_ids() -> None:
    raw: dict[str, object] = json.loads(SAVED.read_text())
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        raw["trace"]
    )
    response: ExtractiveInventory = ExtractiveInventory.model_validate_json(
        TypeAdapter(str).validate_python(traces[1]["response"])
    )
    context: ClarificationContext = ClarificationContextBuilder().build(
        (document,), [], [], [], ModelProfile("test", StructuredMode.JSON_TEXT, 16384, 2048)
    )
    part: ContextPart = replace(context.part, extraction_contract_version="requirements-5")
    with pytest.raises(SourceInventoryValidationFailure) as caught:
        bind_inventory(response, part)
    for alias in ("f1:14:46", "f12:0:56", "f14:53:77", "f16"):
        assert alias in caught.value.diagnostic
    assert "cite these ranges" in caught.value.diagnostic


def test_parser_heading_evidence_is_explicit_without_changing_historical_requests() -> None:
    raw: dict[str, object] = json.loads(SAVED.read_text())
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), ContextPolicy(32768, 6912, 256)
    )
    current: ContextPack = builder.build((document,), "")
    payload: dict[str, object] = json.loads(current.parts[0].messages[1].content)
    fragments: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        payload["fragments"]
    )
    by_id: dict[str, dict[str, object]] = {
        TypeAdapter(str).validate_python(item["fragment_id"]): item for item in fragments
    }
    assert by_id["f0"]["parser_section_heading"] is True
    assert by_id["f5"]["parser_section_heading"] is True
    for alias in ("f1:14:46", "f12:0:56", "f14:53:77", "f16"):
        assert by_id[alias]["parser_section_heading"] is False
    historical: ContextPack = builder.for_prompt_version("extract-13").build((document,), "")
    old_payload: dict[str, object] = json.loads(historical.parts[0].messages[1].content)
    old_fragments: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
        old_payload["fragments"]
    )
    assert all("parser_section_heading" not in item for item in old_fragments)
