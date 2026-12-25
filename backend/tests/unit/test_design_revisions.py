from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    previous_design,
    require_replaceable,
)
from solution_architect_ai.application.models.inbound.first_design import DesignChange, PriorDesign
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def test_revision_preserves_grounding_but_distinguishes_advice_from_evidence() -> None:
    model: ArchitectureModel = pinned_boundary_model(uuid4())
    assert model.analysis
    model = replace(model, analysis=replace(model.analysis, completed_at=datetime.now(UTC)))
    before: FirstDesignContext = first_context(model)
    previous: PriorDesign = previous_design(model, "Перенести кэш на экран", "proposal")
    revised: FirstDesignContext = first_context(model, previous=previous)
    assert before.grounds == revised.grounds
    assert before.input_digest != revised.input_digest
    assert previous.instruction in revised.manifest_json
    assert previous.instruction not in before.manifest_json
    assert len(previous.objects) == len(model.objects)
    assert len(previous.links) == len(model.relationships)


def test_no_replacement_of_imported_catalogue() -> None:
    with pytest.raises(ProposalBaseChanged):
        require_replaceable(pinned_boundary_model(uuid4()))


def test_revision_requires_an_identifiable_parent_and_nonempty_comment() -> None:
    parent: UUID = uuid4()
    with pytest.raises(ValidationError) as rejected:
        DesignChange(parent_id=parent, review_digest="a" * 64, instruction="   ")
    assert rejected.value.errors()[0]["loc"] == ("instruction",)
