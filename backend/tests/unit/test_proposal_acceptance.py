from dataclasses import replace
from uuid import uuid4

import pytest

from backend.test_helpers.data_flows import REFERENCE_FLOW, data_record
from backend.test_helpers.proposal_acceptance import acceptance_record, sketch_reviewed_record
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_manifest import (
    MANIFEST_ADAPTER,
    DesignContextManifest,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.design.design_serialization import (
    canonical_payload,
    digest_text,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_applicability import (
    current_readiness_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_lifecycle import (
    proposal_actions,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_review_context import (
    proposal_context,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_revision import (
    attach_previous_proposal,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
    PreviousProposal,
    ProposalSketchContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchView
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


@pytest.mark.parametrize("revised", [False, True])
def test_sketch_backed_ready_context_preserves_review_and_acceptance(revised: bool) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    sketch: SketchView
    record, sketch = sketch_reviewed_record(record, base, revised=revised)
    codec: JsonArchitectureCodec = JsonArchitectureCodec()

    context: DesignContext = proposal_context(record, base.model)
    ready: ProposalView = current_readiness_view(record, base, codec)
    accepted: ArchitectureModel = validated_candidate(record, base, codec)

    assert context.manifest_json == record.context_json
    assert context.input_digest == record.view.input_digest
    assert ready.status == ProposalStatus.READY
    assert ready.source_sketch_id == sketch.sketch_id
    assert tuple(proposal_actions(ready.status, write=True, accept=True)) == (
        "reject",
        "revise",
        "accept",
    )
    assert codec.encode(accepted) == record.candidate_json
    assert ready.review_digest == record.view.review_digest
    assert ready.diff == record.view.diff


@pytest.mark.parametrize("mismatch", ["missing_snapshot", "different_sketch", "different_base"])
def test_reconstructed_review_cannot_substitute_a_sketch_or_its_source_basis(mismatch: str) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = acceptance_record(uuid4(), uuid4(), uuid4(), "a" * 40)
    record, _ = sketch_reviewed_record(record, base, revised=False)
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(record.context_json)
    assert manifest.source_sketch is not None
    snapshot: ProposalSketchContext = manifest.source_sketch
    if mismatch == "missing_snapshot":
        manifest = replace(manifest, source_sketch=None)
    elif mismatch == "different_sketch":
        manifest = replace(manifest, source_sketch=replace(snapshot, sketch_id=uuid4()))
    else:
        manifest = replace(manifest, source_sketch=replace(snapshot, model_digest="f" * 64))
    encoded: str = canonical_payload(manifest, MANIFEST_ADAPTER)
    record = replace(
        record,
        context_json=encoded,
        state=ProposalState.from_view(
            ProposalView.model_validate(
                record.view.model_dump() | {"input_digest": digest_text(encoded)}
            )
        ),
    )

    with pytest.raises(ArchitectureFailure) as error:
        proposal_context(record, base.model)

    assert error.value.code == "proposal_review_conflict"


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
        state=ProposalState.from_view(
            preview_view(initial, response, candidate, record.pins_json, context)
        ),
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
    if field == "diff":
        with pytest.raises(ValueError, match="READY requires"):
            record.view.model_copy(update={"diff": ()})
        return
    changed: ProposalRecord = record.with_view(
        record.view.model_copy(update={"review_digest": "b" * 64})
    )
    with pytest.raises(ArchitectureFailure) as error:
        validated_candidate(changed, base, JsonArchitectureCodec())
    assert error.value.code == "proposal_review_conflict"


@pytest.mark.parametrize("revised", [False, True])
def test_data_scope_and_selected_flow_survive_frozen_sketch_handoff_and_acceptance(
    revised: bool,
) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = data_record()
    record = replace(
        record,
        command=StartProposal.model_validate(
            record.command.model_dump() | {"data_subject_id": REFERENCE_FLOW}
        ),
        state=ProposalState.from_view(
            ProposalView.model_validate(
                record.view.model_dump() | {"data_subject_id": REFERENCE_FLOW}
            )
        ),
    )
    sketch: SketchView
    record, sketch = sketch_reviewed_record(record, base, revised=revised)
    assert record.view.status == "ready"
    assert record.view.design_scope == "data_flows"
    assert record.view.data_subject_id == REFERENCE_FLOW
    assert record.view.source_sketch_id == sketch.sketch_id
    context: DesignContext = proposal_context(record, base.model)
    assert context.design_scope == "data_flows"
    assert context.data_subject_id == REFERENCE_FLOW
    manifest: DesignContextManifest = MANIFEST_ADAPTER.validate_json(context.manifest_json)
    assert manifest.source_sketch is not None
    assert manifest.source_sketch.graph == sketch.graph
    candidate: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    assert JsonArchitectureCodec().encode(candidate) == record.candidate_json
