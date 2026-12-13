import json
from pathlib import Path
from typing import Final
from uuid import uuid4

import pytest

from solution_architect_ai.application.internal.policies.contained_claims import (
    remove_contained_claims,
)
from solution_architect_ai.application.internal.policies.extraction_results import (
    completed_extraction,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
    RequirementView,
)
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.requirements import RequirementCategory

SAVED: Final[Path] = (
    Path(__file__).parents[3]
    / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results/resume-primary-A-429c99b.json"
)


def test_saved_A_contained_prefixes_do_not_survive_beside_their_complete_authentic_norms() -> None:
    payload: dict[str, object] = json.loads(SAVED.read_text())["run"]
    view: ExtractionView = ExtractionView.model_validate(
        {
            key: value
            for key, value in payload.items()
            if key in ExtractionView.model_json_schema()["properties"]
        }
    )
    parts: list[PartResult] = [
        PartResult(
            part_id="saved",
            requirements=view.requirements,
            fragment_ids=list(
                {
                    source.fragment_id
                    for requirement in view.requirements
                    for source in requirement.sources
                }
            ),
        )
    ]
    current: ExtractionView = completed_extraction(view, parts, 1, finalize=False)
    assert view.requirements[12] not in current.requirements
    assert view.requirements[13] in current.requirements
    assert view.requirements[70] not in current.requirements
    assert view.requirements[22] in current.requirements
    historical: ExtractionView = view.model_copy(deep=True)
    historical.contract_version = "requirements-4"
    assert (
        completed_extraction(historical, parts, 1, finalize=False).requirements == view.requirements
    )


@pytest.mark.parametrize("change", ["version", "locator", "quote", "contradiction"])
def test_containment_cannot_cross_source_identity_or_remove_a_distinct_claim(change: str) -> None:
    payload: dict[str, object] = json.loads(SAVED.read_text())["run"]
    view: ExtractionView = ExtractionView.model_validate(
        {
            key: value
            for key, value in payload.items()
            if key in ExtractionView.model_json_schema()["properties"]
        }
    )
    prefix: RequirementView = view.requirements[12]
    full: RequirementView = view.requirements[13]
    match change:
        case "version":
            full.sources[0].version_id = uuid4()
        case "locator":
            assert full.sources[0].locator is not None
            full.sources[0].locator.path += ":different"
        case "quote":
            prefix.sources[0].quote = "A distinct rule on the same physical line."
            prefix.original_text = prefix.normalized_text = prefix.sources[0].quote
        case "contradiction":
            prefix.category = RequirementCategory.CONTRADICTION
    assert remove_contained_claims([prefix, full]) == [prefix, full]
