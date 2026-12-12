from typing import Final
from uuid import uuid4

import pytest

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
    ContextPart,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsInventory,
)
from solution_architect_ai.application.internal.validation.extraction_inventory import (
    validate_primary_inventory,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator

RULE: Final[str] = "Calendar integration is excluded."


def source_part() -> ContextPart:
    fragment: ContextFragment = ContextFragment(
        uuid4(),
        uuid4(),
        "a" * 64,
        uuid4(),
        SourceLocator(LocatorKind.LINES, 1, 1),
        RULE,
        0,
        len(RULE),
    )
    return ContextPart("inventory", (fragment,), (), 0)


def test_uncited_primary_source_is_not_reported_as_complete_extraction() -> None:
    with pytest.raises(EvidenceValidationFailure, match="uncited primary fragments: f0"):
        validate_primary_inventory(
            RequirementsInventory(requirements=[], gaps=[], contradictions=[]), source_part()
        )


def test_explicit_non_requirement_inventory_must_reference_available_fragments() -> None:
    with pytest.raises(EvidenceValidationFailure, match="unknown inventory fragment"):
        validate_primary_inventory(
            RequirementsInventory(
                requirements=[], gaps=[], contradictions=[], non_requirement_fragments=["invented"]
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
            requirements=[], gaps=[], contradictions=[], non_requirement_fragments=["f0"]
        ),
        context,
    )
