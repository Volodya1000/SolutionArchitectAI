"""Byte-level fixtures captured from main at 70c6d187 before module extraction."""

from pathlib import Path
from typing import Final, Literal
from uuid import UUID

import pytest
from pydantic import BaseModel, TypeAdapter

from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.interactions.interaction_context import (
    interaction_prompt,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    applicability_revision_digest,
    preview_view,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import ProposalView
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


class FrozenDesignCase(BaseModel):
    scope: Literal["component_responsibility", "data_flows", "interactions"]
    base_json: str
    base_model_json: str
    requirement_id: UUID
    requirement_revision: int
    view_id: UUID
    request_text: str
    proposal_id: UUID
    response_json: str
    manifest_json: str
    input_digest: str
    prompt: str | None
    preview_json: str
    pins_json: str
    proposal_view_json: str
    applicability_revision_digest: str


CASES: Final[list[FrozenDesignCase]] = TypeAdapter(list[FrozenDesignCase]).validate_json(
    (Path(__file__).parents[1] / "fixtures/backend_refactor/design.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.scope)
def test_saved_manifest_digest_prompt_and_preview_are_unchanged(case: FrozenDesignCase) -> None:
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    model: ArchitectureModel = TypeAdapter(ArchitectureModel).validate_json(case.base_model_json)
    assert codec.encode(model) == case.base_json
    context: DesignContext = build_context(
        model,
        EntityRevision(case.requirement_id, case.requirement_revision),
        case.view_id,
        case.request_text,
        design_scope=case.scope,
    )
    candidate: DesignPreview = preview(
        context, DesignResponse.model_validate_json(case.response_json), case.proposal_id, codec
    )

    assert context.manifest_json == case.manifest_json
    assert context.input_digest == case.input_digest
    assert TypeAdapter(DesignPreview).dump_json(candidate).decode() == case.preview_json
    saved_view: ProposalView = ProposalView.model_validate_json(case.proposal_view_json)
    rebuilt_view: ProposalView = preview_view(
        saved_view,
        DesignResponse.model_validate_json(case.response_json),
        candidate,
        case.pins_json,
        context,
    )
    assert rebuilt_view.model_dump_json() == case.proposal_view_json
    assert (
        applicability_revision_digest(saved_view, UUID(int=9)) == case.applicability_revision_digest
    )
    if case.prompt is not None:
        assert interaction_prompt(context) == case.prompt
