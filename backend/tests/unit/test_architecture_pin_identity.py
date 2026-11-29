from dataclasses import replace
from uuid import UUID

import pytest

from backend.test_helpers.architecture_pin_boundaries import (
    changed_inline_pin,
    pinned_boundary_model,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator


@pytest.mark.parametrize("owner", ["requirement", "rule", "analysis"])
@pytest.mark.parametrize("changed_field", ["document_id", "version_id", "sha256"])
def test_inline_source_identity_cannot_contradict_catalogue_origin(
    owner: str, changed_field: str
) -> None:
    model: ArchitectureModel = pinned_boundary_model(UUID(int=1))
    changed: ArchitectureModel = changed_inline_pin(model, owner, changed_field)
    expected_field: str = (
        f"{'analysis.sources' if owner == 'analysis' else 'evidence'}.{changed_field}"
    )
    assert any(
        issue.code == "source_origin_mismatch" and issue.field == expected_field
        for issue in validate_model(changed).issues
    )


def test_inline_fragment_and_display_fields_may_differ_within_same_origin() -> None:
    model: ArchitectureModel = pinned_boundary_model(UUID(int=1))
    pin: SourcePin = replace(
        model.requirements[0].evidence[0],
        alias="Another section",
        path="display/path",
        section="Section2",
        fragment_id=UUID(int=700),
        locator=SourceLocator(LocatorKind.LINES, 2, 3),
        quote="Different fragment text",
    )
    changed: ArchitectureModel = replace(
        model, requirements=(replace(model.requirements[0], evidence=(pin,)),)
    )
    assert validate_model(changed).valid
