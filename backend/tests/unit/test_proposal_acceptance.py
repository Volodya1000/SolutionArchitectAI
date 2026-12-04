from dataclasses import replace
from uuid import uuid4

import pytest

from backend.test_helpers.proposal_acceptance import acceptance_record
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design_context import build_context
from solution_architect_ai.application.internal.architecture.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposal_mapping import preview_view
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposal_revision import (
    attach_previous_proposal,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
    PreviousProposal,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


def test_exact_candidate_revalidates_the_saved_model_with_preallocated_ids() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    candidate: ArchitectureModel = validated_candidate(record, base, codec)
    assert codec.encode(candidate) == record.candidate_json
    assert len(candidate.decisions) == 1
    assert len(candidate.views[0].nodes) == 1
    assert candidate.views[0].nodes[0].object_id == next(
        item.id for item in base.model.objects if item.name == "Loader"
    )
    assert {item.id: item for item in candidate.objects} == {
        item.id: item for item in base.model.objects
    }


def test_revised_candidate_reproduces_the_frozen_previous_proposal_context() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    command: StartProposal = record.command.model_copy(
        update={"parent_proposal_id": uuid4(), "feedback": "Keep the existing loader."}
    )
    context: DesignContext = build_context(
        base.model,
        EntityRevision(command.requirement_id, command.requirement_revision),
        command.view_id,
        command.request_text,
        command.feedback,
    )
    context = attach_previous_proposal(
        context,
        PreviousProposal(
            ProposalStatus.REJECTED,
            "Keep the existing loader.",
            None,
            "Reuse loading",
            "Separate loader",
            None,
            (),
            (),
        ),
    )
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    candidate: DesignPreview = preview(context, response, record.view.proposal_id, codec)
    assert candidate.candidate is not None
    initial: ProposalView = record.view.model_copy(
        update={
            "parent_proposal_id": command.parent_proposal_id,
            "feedback": command.feedback,
            "input_digest": context.input_digest,
        }
    )
    record = replace(
        record,
        command=command,
        context_json=context.manifest_json,
        candidate_json=codec.encode(candidate.candidate),
        view=preview_view(initial, response, candidate, record.pins_json, context),
    )

    accepted: ArchitectureModel = validated_candidate(record, base, codec)

    assert codec.encode(accepted) == record.candidate_json
    assert len(accepted.decisions) == 1


@pytest.mark.parametrize("field", ["context_json", "candidate_json", "pins_json", "response_json"])
def test_modified_saved_artifacts_cannot_be_accepted(field: str) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    mutations: dict[str, ProposalRecord] = {
        "context_json": replace(record, context_json="{}"),
        "candidate_json": replace(record, candidate_json=record.base_json),
        "pins_json": replace(record, pins_json=record.pins_json.replace("a" * 40, "b" * 40)),
        "response_json": replace(
            record, response_json=(record.response_json or "").replace('"R1"', '"R999"')
        ),
    }
    changed: ProposalRecord = mutations[field]
    with pytest.raises(ArchitectureFailure) as error:
        validated_candidate(changed, base, JsonArchitectureCodec())
    assert error.value.code == "proposal_review_conflict"


@pytest.mark.parametrize("field", ["diff", "review_digest"])
def test_modified_visible_review_cannot_be_accepted(field: str) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    changed: ProposalRecord = replace(
        record, view=record.view.model_copy(update={field: () if field == "diff" else "b" * 64})
    )
    with pytest.raises(ArchitectureFailure) as error:
        validated_candidate(changed, base, JsonArchitectureCodec())
    assert error.value.code == "proposal_review_conflict"
