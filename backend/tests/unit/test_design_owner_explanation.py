from uuid import uuid4
from zipfile import ZipFile

from backend.test_helpers.proposals import proposal_record
from solution_architect_ai.application.internal.architecture.design.design_explanations import (
    owner_constraint_explanation,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CreateInternalComponent,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import ProposalView
from solution_architect_ai.domain.architecture.model import ArchitectureObject, ObjectKind
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import load_dataset
from tools.design_evaluation.run_models import RunResult
from tools.design_evaluation.runner import case_context


def test_safe_system_owner_explains_why_catalog_data_cannot_be_the_requested_owner() -> None:
    context: DesignContext = case_context(load_dataset().cases[7])
    system: ArchitectureObject = next(
        item for item in context.model.objects if item.kind == ObjectKind.SYSTEM
    )
    data: ArchitectureObject = next(
        item for item in context.model.objects if item.kind == ObjectKind.DATA
    )
    alias: str = next(item.alias for item in context.aliases if item.ref.id == system.id)
    choice: CreateInternalComponent = CreateInternalComponent(
        tag="create_internal_component",
        local_key="new",
        name="New",
        owner_ref=alias,
        responsibility="Responsibility",
        necessity="Necessity",
    )
    message: str = owner_constraint_explanation(context, choice)
    assert str(system.id) in message
    assert str(data.id) in message
    assert "SYSTEM" in message
    assert "DATA" in message
    assert data.name in message


def test_creation_guard_is_a_valid_question_card_with_owner_constraint_and_no_candidate() -> None:
    context: DesignContext = case_context(load_dataset().cases[7])
    with ZipFile("docs/technical/evidence/stage6-json-fix-2026-12-02/series-full.zip") as archive:
        run: RunResult = RunResult.model_validate_json(archive.read("DR-08-1.json"))
    assert run.result is not None
    checked: DesignPreview = preview(context, run.result, uuid4(), JsonArchitectureCodec())
    card: ProposalView = preview_view(
        proposal_record(uuid4()).view, run.result, checked, "{}", context
    )
    assert card.status == "needs_input"
    assert card.candidate_digest is None
    assert card.rationale is None
    assert card.alternative is None
    assert card.question is not None
    assert "DATA" in card.question
    assert (
        str(next(item.id for item in context.model.objects if item.kind == ObjectKind.DATA))
        in card.question
    )
    assert not card.diff
