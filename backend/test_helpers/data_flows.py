"""Synthetic independent data-flow scenarios; no reporting-system oracle is model input."""

from dataclasses import replace
from hashlib import sha256
from typing import Final
from uuid import UUID, uuid4

from pydantic import TypeAdapter

from backend.test_helpers.proposal_acceptance import acceptance_record
from backend.test_helpers.proposals import running_record
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_preview import preview
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DataFlowOperation,
    DataSetOperation,
    DesignAlternative,
    DesignCitation,
    DesignClaim,
    DesignDataProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
    View,
    ViewEdge,
    ViewNode,
)
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

DATA: Final[UUID] = UUID("80000000-0000-4000-8000-000000000001")
REFERENCE: Final[UUID] = UUID("80000000-0000-4000-8000-000000000002")
DAILY_FLOW: Final[UUID] = UUID("80000000-0000-4000-8000-000000000003")
REFERENCE_FLOW: Final[UUID] = UUID("80000000-0000-4000-8000-000000000004")


def data_record(
    basis: tuple[ProposalRecord, VerifiedProposalBase] | None = None,
) -> tuple[ProposalRecord, VerifiedProposalBase, DesignContext, DesignResponse]:
    original: ProposalRecord
    verified: VerifiedProposalBase
    original, verified = basis or acceptance_record(uuid4(), uuid4(), uuid4(), "c" * 40)
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    model: ArchitectureModel = data_model(verified.model)
    decoded_model: ArchitectureModel | None = codec.decode(codec.encode(model)).model
    assert decoded_model is not None
    model = replace(
        decoded_model,
        objects=tuple(
            next(item for item in decoded_model.objects if item.id == original_object.id)
            for original_object in model.objects
        ),
    )
    context: DesignContext = build_context(
        model,
        verified.pins.requirement_refs[0],
        original.command.view_id,
        "Change directory readiness and its transfer window.",
        design_scope="data_flows",
    )
    response: DesignResponse = data_response(context)
    digest: str = sha256(codec.encode(model).encode()).hexdigest()
    pins: ProposalBasePins = replace(verified.pins, digest=digest)
    pins_json: str = TypeAdapter(ProposalBasePins).dump_json(pins).decode()
    command: StartProposal = StartProposal.model_validate(
        original.command.model_dump()
        | {
            "design_scope": "data_flows",
            "request_text": context.request_text,
            "expected_digest": digest,
        }
    )
    initial: ProposalView = ProposalView.model_validate(
        running_record(original).view.model_dump()
        | {
            "status": "running",
            "design_scope": "data_flows",
            "input_digest": context.input_digest,
            "request_text": context.request_text,
            "base_digest": digest,
        }
    )
    candidate: DesignPreview = preview(context, response, original.view.proposal_id, codec)
    assert candidate.status == "ready", candidate.diagnostics
    assert candidate.candidate is not None
    record: ProposalRecord = replace(
        original,
        command=command,
        base_json=codec.encode(model),
        context_json=context.manifest_json,
        pins_json=pins_json,
        state=ProposalState.from_view(
            preview_view(initial, response, candidate, pins_json, context)
        ),
        candidate_json=codec.encode(candidate.candidate),
        response_json=response.model_dump_json(),
    )
    return record, VerifiedProposalBase(model, pins), context, response


def data_model(base: ArchitectureModel) -> ArchitectureModel:
    owner: ArchitectureObject = base.objects[0]
    storage: ArchitectureObject = base.objects[1]
    daily: ArchitectureObject = ArchitectureObject(
        DATA,
        "Daily sales",
        ObjectKind.DATA,
        storage.provenance,
        owner_id=owner.id,
        storage_id=storage.id,
        attributes=(
            Attribute("periodicity", "Every day"),
            Attribute("retention_period", "7 years"),
        ),
    )
    reference: ArchitectureObject = ArchitectureObject(
        REFERENCE,
        "Directory",
        ObjectKind.DATA,
        storage.provenance,
        owner_id=owner.id,
        storage_id=storage.id,
        attributes=(
            Attribute("periodicity", "On change"),
            Attribute("readiness", "Ready at 06:00"),
            Attribute("classification", "Internal"),
        ),
    )
    daily_flow: Relationship = Relationship(
        DAILY_FLOW,
        "Daily upload",
        RelationshipKind.DATA_FLOW,
        owner.id,
        storage.id,
        storage.provenance,
        RelationshipSemantics((DATA,), access_mode=AccessMode.WRITE),
        attributes=(
            Attribute("periodicity", "Every day"),
            Attribute("transfer_window", "01:00-02:00"),
            Attribute("encoding", "UTF-8"),
        ),
    )
    reference_flow: Relationship = Relationship(
        REFERENCE_FLOW,
        "Directory delivery",
        RelationshipKind.DATA_FLOW,
        storage.id,
        owner.id,
        storage.provenance,
        RelationshipSemantics((REFERENCE,), access_mode=AccessMode.READ),
        attributes=(
            Attribute("periodicity", "On change"),
            Attribute("transfer_window", "06:00-07:00"),
            Attribute("encoding", "Windows-1251"),
        ),
    )
    source: ViewNode = ViewNode(uuid4(), owner.id)
    target: ViewNode = ViewNode(uuid4(), storage.id)
    view: View = replace(
        base.views[0],
        nodes=(source, target),
        edges=(
            ViewEdge(uuid4(), daily_flow.id, source.id, target.id, access_mode=AccessMode.WRITE),
            ViewEdge(uuid4(), reference_flow.id, target.id, source.id, access_mode=AccessMode.READ),
        ),
    )
    return replace(
        base,
        objects=(*base.objects, daily, reference),
        relationships=(daily_flow, reference_flow),
        views=(view,),
        tree_order=(*(folder.id for folder in base.folders), view.id),
    )


def alias(context: DesignContext, identifier: UUID) -> str:
    return next(item.alias for item in context.aliases if item.ref.id == identifier)


def data_response(context: DesignContext) -> DesignResponse:
    owner: ArchitectureObject = context.model.objects[0]
    storage: ArchitectureObject = context.model.objects[1]
    requirement: str = next(
        item.alias
        for item in context.aliases
        if item.ref.kind == SubjectKind.REQUIREMENT and item.ref.id == context.requirement_ref.id
    )
    evidence: list[DesignCitation] = [DesignCitation(ref=requirement, quote="Load daily.")]
    return DesignResponse(
        result=DesignDataProposal(
            tag="propose_data_flow",
            requirement_ref=requirement,
            rationale=DesignClaim(
                statement="Use the later directory readiness.", evidence=tuple(evidence)
            ),
            alternative=DesignAlternative(
                description="Keep the current window.",
                consequences="Directory delivery may be delayed.",
                boundaries="Daily upload remains unchanged.",
                evidence=tuple(evidence),
            ),
            unknown_conditions=(),
            operations=(
                DataSetOperation(
                    tag="upsert_data_set",
                    local_key="directory",
                    existing_ref=alias(context, REFERENCE),
                    name="Directory",
                    owner_ref=alias(context, owner.id),
                    storage_ref=alias(context, storage.id),
                    periodicity="On change",
                    readiness="Ready at 08:00",
                    evidence=tuple(evidence),
                ),
                DataFlowOperation(
                    tag="upsert_data_flow",
                    local_key="directory_flow",
                    existing_ref=alias(context, REFERENCE_FLOW),
                    name="Directory delivery",
                    source_ref=alias(context, storage.id),
                    target_ref=alias(context, owner.id),
                    data_refs=("directory",),
                    access_mode="read",
                    periodicity="On change",
                    transfer_window="08:00-09:00",
                    evidence=tuple(evidence),
                ),
            ),
        )
    )
