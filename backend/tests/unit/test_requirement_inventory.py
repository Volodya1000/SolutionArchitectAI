from functools import partial
from typing import Final
from uuid import uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    NonRequirementFragment,
    RequirementsInventory,
)
from solution_architect_ai.application.internal.validation.extraction_inventory import (
    validate_primary_inventory,
)
from solution_architect_ai.application.internal.validation.structured_response_validator import (
    validate_value,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    SourceInventoryValidationFailure,
)
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator

RULE: Final[str] = "Calendar integration is excluded."


def source_part(text: str = RULE, locator: SourceLocator | None = None) -> ContextPart:
    fragment: ContextFragment = ContextFragment(
        uuid4(),
        uuid4(),
        "a" * 64,
        uuid4(),
        locator or SourceLocator(LocatorKind.LINES, 1, 1),
        text,
        0,
        len(text),
    )
    return ContextPart("inventory", (fragment,), (), 0)


def test_uncited_primary_source_is_not_reported_as_complete_extraction() -> None:
    with pytest.raises(SourceInventoryValidationFailure, match="uncited primary fragments: f0"):
        validate_primary_inventory(
            RequirementsInventory(
                requirements=[], gaps=[], contradictions=[], non_requirement_fragments=[]
            ),
            source_part(),
        )


def test_explicit_non_requirement_inventory_must_reference_available_fragments() -> None:
    with pytest.raises(SourceInventoryValidationFailure, match="unknown inventory fragment"):
        validate_primary_inventory(
            RequirementsInventory(
                requirements=[],
                gaps=[],
                contradictions=[],
                non_requirement_fragments=[
                    NonRequirementFragment(
                        fragment_id="invented", kind="section_heading", reason="Title"
                    )
                ],
            ),
            source_part(),
        )


def test_cited_primary_or_explicit_metadata_coverage_preserves_the_original_source() -> None:
    context: ContextPart = source_part()
    before: ContextPart = context
    payload: RequirementsInventory = RequirementsInventory.model_validate(
        {
            "requirements": [
                {
                    "category": "constraint",
                    "original_text": RULE,
                    "normalized_text": RULE,
                    "evidence": [{"fragment_id": "f0", "quote": RULE}],
                }
            ],
            "gaps": [],
            "contradictions": [],
            "non_requirement_fragments": [],
        }
    )
    validate_primary_inventory(payload, context)
    assert context == before
    validate_primary_inventory(
        RequirementsInventory(
            requirements=[],
            gaps=[],
            contradictions=[],
            non_requirement_fragments=[
                NonRequirementFragment(
                    fragment_id="f0", kind="section_heading", reason="Document title"
                )
            ],
        ),
        source_part("# Case study"),
    )


def test_table_data_cannot_be_discarded_as_heading_metadata() -> None:
    context: ContextPart = source_part(
        "Only before confirmation",
        SourceLocator(
            LocatorKind.TABLE_CELL,
            1,
            1,
            "Operation | Condition",
            "body/block/2/row/4/cell/2/block/1",
        ),
    )
    payload: RequirementsInventory = RequirementsInventory(
        requirements=[],
        gaps=[],
        contradictions=[],
        non_requirement_fragments=[
            NonRequirementFragment(fragment_id="f0", kind="section_heading", reason="A table label")
        ],
    )
    with pytest.raises(SourceInventoryValidationFailure, match="table data must be cited"):
        validate_primary_inventory(payload, context)


def test_administrative_inventory_cannot_be_omitted_from_structured_response() -> None:
    with pytest.raises(ValidationError, match="non_requirement_fragments"):
        RequirementsInventory.model_validate({"requirements": [], "gaps": [], "contradictions": []})


def test_body_clause_cannot_be_relabelled_as_a_parser_identified_heading() -> None:
    context: ContextPart = source_part(RULE, SourceLocator(LocatorKind.LINES, 3, 3, "Scope"))
    payload: RequirementsInventory = RequirementsInventory(
        requirements=[],
        gaps=[],
        contradictions=[],
        non_requirement_fragments=[
            NonRequirementFragment(
                fragment_id="f0", kind="section_heading", reason="Source heading"
            )
        ],
    )
    with pytest.raises(SourceInventoryValidationFailure, match="not a source heading"):
        validate_primary_inventory(payload, context)


def test_incomplete_inventory_uses_schema_recovery_and_retains_the_rejected_payload() -> None:
    payload: RequirementsInventory = RequirementsInventory(
        requirements=[], gaps=[], contradictions=[], non_requirement_fragments=[]
    )
    with pytest.raises(StructuredGenerationFailure) as failure:
        validate_value(payload, partial(validate_primary_inventory, part=source_part()))
    assert failure.value.reason == StructuredErrorCode.SCHEMA_INVALID
    assert failure.value.retryable
    assert failure.value.payload_json == payload.model_dump_json()
    assert failure.value.diagnostic == "non_requirement_fragments: uncited primary fragments: f0"
