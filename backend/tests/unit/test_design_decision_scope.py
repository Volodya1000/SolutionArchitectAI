from dataclasses import replace
from uuid import UUID, uuid4

import pytest

from backend.test_helpers.proposal_acceptance import acceptance_record, acceptance_response
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_decisions import (
    decision_question,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.checks import Freshness
from solution_architect_ai.domain.architecture.common import (
    EntityRevision,
    Provenance,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    DecisionStatus,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


@pytest.mark.parametrize("same_component", [True, False])
def test_accepted_assignment_with_another_id_never_creates_a_second_decision(
    same_component: bool,
) -> None:
    _record: ProposalRecord
    base: VerifiedProposalBase
    _record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    component: ArchitectureObject = next(
        item for item in base.model.objects if item.kind == ObjectKind.COMPONENT
    )
    selected: Requirement = base.model.requirements[0]
    other_id: UUID = uuid4()
    decision: Decision = Decision(
        uuid4(),
        "An independently authored assignment",
        "Another boundary",
        Provenance("manual", "architect"),
        status=DecisionStatus.ACCEPTED,
        revision=6,
        requirement_refs=(EntityRevision(selected.id, selected.revision),),
        subject_refs=(
            SubjectRef(SubjectKind.OBJECT, component.id if same_component else other_id, 1),
        ),
        freshness=Freshness.CURRENT,
    )
    model: ArchitectureModel = replace(
        base.model,
        decisions=(decision,),
        objects=(*base.model.objects, replace(component, id=other_id)),
    )
    context: DesignContext = build_context(
        model,
        EntityRevision(selected.id, selected.revision),
        model.views[0].id,
        "Assign responsibility",
    )
    result: DesignPreview = preview(
        context, acceptance_response(context, component.id), uuid4(), JsonArchitectureCodec()
    )
    assert result.status == ("already_accounted" if same_component else "needs_input")
    assert not result.diff
    assert result.candidate is None or result.candidate.decisions == (decision,)
    assert any(
        str(decision.id) in issue.message and "6" in issue.message for issue in result.diagnostics
    )


@pytest.mark.parametrize("status", [DecisionStatus.REJECTED, DecisionStatus.SUPERSEDED])
def test_inactive_decision_does_not_block_a_new_assignment(status: DecisionStatus) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    selected: Requirement = base.model.requirements[0]
    decision: Decision = Decision(
        uuid4(),
        "Old",
        "Alternative",
        Provenance("manual", "architect"),
        status=status,
        requirement_refs=(EntityRevision(selected.id, selected.revision),),
    )
    model: ArchitectureModel = replace(base.model, decisions=(decision,))
    context: DesignContext = build_context(
        model, EntityRevision(selected.id, selected.revision), model.views[0].id, "Assign"
    )
    result: DesignPreview = preview(
        context,
        DesignResponse.model_validate_json(record.response_json or ""),
        uuid4(),
        JsonArchitectureCodec(),
    )
    assert result.status == "ready"
    assert result.candidate is not None
    assert result.candidate.decisions[0] == decision


def test_independent_requirement_decision_is_not_a_component_assignment_conflict() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    selected: Requirement = base.model.requirements[0]
    # A typed requirement subject is an independent requirement decision; no component assignment is claimed.
    decision: Decision = Decision(
        uuid4(),
        "Requirement interpretation",
        "Alternative",
        Provenance("manual", "architect"),
        status=DecisionStatus.ACCEPTED,
        requirement_refs=(EntityRevision(selected.id, selected.revision),),
        subject_refs=(SubjectRef(SubjectKind.REQUIREMENT, selected.id, selected.revision),),
    )
    model: ArchitectureModel = replace(base.model, decisions=(decision,))
    context: DesignContext = build_context(
        model, EntityRevision(selected.id, selected.revision), model.views[0].id, "Assign"
    )
    result: DesignPreview = preview(
        context,
        DesignResponse.model_validate_json(record.response_json or ""),
        uuid4(),
        JsonArchitectureCodec(),
    )
    assert result.status == "ready"


def test_accepted_historical_requirement_revision_requires_review_instead_of_a_new_assignment() -> (
    None
):
    _record: ProposalRecord
    base: VerifiedProposalBase
    _record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    component: ArchitectureObject = next(
        item for item in base.model.objects if item.kind == ObjectKind.COMPONENT
    )
    selected: Requirement = replace(base.model.requirements[0], revision=2)
    decision: Decision = Decision(
        uuid4(),
        "Historical basis",
        "Alternative",
        Provenance("manual", "architect"),
        status=DecisionStatus.ACCEPTED,
        revision=6,
        requirement_refs=(EntityRevision(selected.id, 1),),
        subject_refs=(SubjectRef(SubjectKind.OBJECT, component.id, 1),),
        freshness=Freshness.STALE,
    )
    model: ArchitectureModel = replace(base.model, requirements=(selected,), decisions=(decision,))
    context: DesignContext = build_context(
        model, EntityRevision(selected.id, 2), model.views[0].id, "Assign"
    )
    result: DesignPreview = preview(
        context, acceptance_response(context, component.id), uuid4(), JsonArchitectureCodec()
    )
    assert result.status == "needs_input"
    assert result.candidate is None
    assert not result.diff
    question: DesignResponse | None = decision_question(context)
    assert question is not None
    assert str(decision.id) in question.model_dump_json()
    assert "6" in question.model_dump_json()


def test_unknown_accepted_decision_scope_is_explicitly_reviewed() -> None:
    _record: ProposalRecord
    base: VerifiedProposalBase
    _record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    selected: Requirement = base.model.requirements[0]
    decision: Decision = Decision(
        uuid4(),
        "Unscoped",
        "Alternative",
        Provenance("manual", "architect"),
        status=DecisionStatus.ACCEPTED,
        revision=6,
        requirement_refs=(EntityRevision(selected.id, selected.revision),),
    )
    model: ArchitectureModel = replace(base.model, decisions=(decision,))
    context: DesignContext = build_context(
        model, EntityRevision(selected.id, selected.revision), model.views[0].id, "Assign"
    )
    assert decision_question(context) is not None
