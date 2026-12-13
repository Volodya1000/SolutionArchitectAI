import json
from dataclasses import replace
from pathlib import Path
from typing import Final, cast
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from backend.test_helpers.proposal_acceptance import acceptance_record
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignClaim,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord

FIXTURE: Final[Path] = Path(__file__).parents[1] / "fixtures/backend_refactor/design.json"


def ready_proposal() -> ProposalView:
    fixtures: list[dict[str, str]] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return ProposalView.model_validate_json(fixtures[0]["proposal_view_json"])


def test_acceptance_cannot_be_created_without_receipt_and_audit() -> None:
    view: ProposalView = ready_proposal()
    with pytest.raises(ValueError, match="transition"):
        view.with_status(ProposalStatus.ACCEPTED)


def test_proposal_copy_cannot_bypass_receipt_validation() -> None:
    with pytest.raises(ValueError, match="audit"):
        ready_proposal().model_copy(update={"status": ProposalStatus.ACCEPTED})


def test_proposal_cannot_be_mutated_after_validation() -> None:
    view: ProposalView = ready_proposal()
    field_name: str = "accepted_version"
    with pytest.raises(ValidationError):
        setattr(view, field_name, -3)


def test_ready_preview_requires_a_candidate_and_review() -> None:
    with pytest.raises(ValueError, match=r"READY|ready"):
        DesignPreview(DesignPreviewStatus.READY)


def test_task_ready_requires_complete_git_identity() -> None:
    with pytest.raises(ValueError, match=r"[Gg]it|READY|ready"):
        TaskBinding(
            UUID(int=1), UUID(int=2), UUID(int=3), UUID(int=4), None, None, None, TaskGitState.READY
        )


def test_task_replace_and_json_restore_revalidate_git_identity() -> None:
    binding: TaskBinding = TaskBinding(
        UUID(int=1),
        UUID(int=2),
        UUID(int=3),
        UUID(int=4),
        "refs/heads/task/00000000-0000-0000-0000-000000000001",
        "a" * 40,
        "b" * 40,
        TaskGitState.READY,
    )
    with pytest.raises(ValueError, match="complete Git"):
        replace(binding, head_sha=None)
    payload: dict[str, object] = json.loads(TypeAdapter(TaskBinding).dump_json(binding))
    payload["base_main_sha"] = None
    with pytest.raises(ValueError, match="complete Git"):
        TypeAdapter(TaskBinding).validate_json(json.dumps(payload))


def test_design_claim_owns_immutable_nonempty_evidence() -> None:
    citations: list[DesignCitation] = [DesignCitation(ref="S1", quote="Evidence")]
    claim: DesignClaim = DesignClaim.model_validate({"statement": "Claim", "evidence": citations})
    citations.clear()

    assert len(claim.evidence) == 1
    assert isinstance(claim.evidence, tuple)
    with pytest.raises(ValueError, match="at least 1 item"):
        claim.model_copy(update={"evidence": ()})


def test_context_copy_cannot_detach_digest_from_manifest() -> None:

    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(UUID(int=1), UUID(int=2), UUID(int=3), "a" * 40)
    context: DesignContext = build_context(
        base.model,
        base.pins.requirement_refs[0],
        record.scoped_command.view_id,
        record.command.request_text,
    )
    with pytest.raises(ValueError, match="digest"):
        replace(context, input_digest="0" * 64)


def test_context_rejects_mutable_aliases_in_a_completed_snapshot() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(UUID(int=1), UUID(int=2), UUID(int=3), "a" * 40)
    context: DesignContext = build_context(
        base.model,
        base.pins.requirement_refs[0],
        record.scoped_command.view_id,
        record.command.request_text,
    )
    with pytest.raises(ValueError, match="mutable values"):
        replace(context, aliases=cast(tuple[DesignAlias, ...], []))


@pytest.mark.parametrize("field", ["data_subject_id", "interaction_subject_id"])
def test_context_copy_preserves_the_design_scope(field: str) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(UUID(int=1), UUID(int=2), UUID(int=3), "a" * 40)
    context: DesignContext = build_context(
        base.model,
        base.pins.requirement_refs[0],
        record.scoped_command.view_id,
        record.command.request_text,
    )
    with pytest.raises(ValueError, match="selection requires"):
        replace(
            context,
            data_subject_id=UUID(int=9) if field == "data_subject_id" else None,
            interaction_subject_id=UUID(int=9) if field == "interaction_subject_id" else None,
        )
