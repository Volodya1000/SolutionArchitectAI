from dataclasses import replace
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import JsonValue

from backend.test_helpers.data_flows import DAILY_FLOW, REFERENCE_FLOW, alias
from backend.test_helpers.interactions import interaction_record
from solution_architect_ai.application.internal.architecture.data.data_design import (
    put_flow_in_views,
)
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.design.design_profile import (
    design_profile,
)
from solution_architect_ai.application.internal.architecture.design.design_selection import (
    focus_interaction_subject,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_discussion import (
    interaction_discussion,
)
from solution_architect_ai.application.internal.architecture.proposals.data_projection import (
    model_data,
)
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    interactions_html,
    model_interactions,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.review.preview import preview
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DataFlowOperation,
    DesignAlternative,
    DesignCitation,
    DesignClaim,
    DesignDataProposal,
    DesignExceptionUse,
    DesignInteractionProposal,
    DesignResponse,
    InteractionDesignResponse,
    InteractionOperation,
    InterfaceOperation,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.prompts.design_prompt import design_messages
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    render_messages,
    token_messages,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.data_models import (
    InteractionRow,
    ModelData,
    ModelDataDiscussion,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.discussion_models import ModelDataSubject
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest
from solution_architect_ai.domain.architecture.common import Provenance, SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    RuleException,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.requirements import EvidenceStatus
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

TRANSPORT_QUOTE: Final[str] = "Use the approved HTTPS endpoint on port 8443."
EXCEPTION_TEXT: Final[str] = "Legacy HTTPS is permitted."
EXCEPTION_BASIS: Final[str] = "Approved by platform policy."
EXCEPTION_QUOTE: Final[str] = EXCEPTION_TEXT + " " + EXCEPTION_BASIS


def test_call_and_reverse_response_share_identity_without_reversing_data_or_mutating_base() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = interaction_record()
    original: str = JsonArchitectureCodec().encode(base.model)
    candidate: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    source: DraftDiagramSource = DraftDiagramSource(version=2, digest="b" * 64)
    calls: ModelInteractions = model_interactions(
        candidate, source, record.view.task_id, "b" * 64, "Черновик №2"
    )
    data: ModelData = model_data(candidate, source, record.view.task_id, "b" * 64, "Черновик №2")
    row: InteractionRow = calls.interactions[0]
    assert (row.initiator.name, row.receiver.name, row.protocol, row.port, row.security) == (
        "Загрузчик",
        "Система учёта",
        "HTTPS",
        "443",
        "TLS",
    )
    assert row.interface is not None
    assert [
        (
            flow.id,
            flow.source.name,
            flow.target.name,
            flow.interaction_id,
            flow.interface.id if flow.interface else None,
        )
        for flow in row.flows
    ] == [(REFERENCE_FLOW, "Система учёта", "Загрузчик", row.id, row.interface.id)]
    assert calls.diagram.edges[0].source_id == row.initiator.id
    assert calls.diagram.edges[0].target_id == row.receiver.id
    assert calls.diagram.edges[0].flow_ids == (REFERENCE_FLOW,)
    assert data.flows[1] == row.flows[0]
    assert next(item for item in candidate.relationships if item.id == DAILY_FLOW) == next(
        item for item in base.model.relationships if item.id == DAILY_FLOW
    )
    assert (
        next(item for item in candidate.views if item.id == base.model.views[0].id)
        == base.model.views[0]
    )
    assert len(candidate.views) == 2
    assert row.usages[0].view_id != base.model.views[0].id
    assert (
        next(item for item in candidate.views if item.id == row.usages[0].view_id).viewpoint
        == "VIEW-01"
    )
    assert JsonArchitectureCodec().encode(base.model) == original
    assert "Система учёта → Загрузчик" in interactions_html(calls)
    assert (
        model_interactions(
            base.model, source, record.view.task_id, "a" * 64, "Черновик №1"
        ).interactions
        == ()
    )


def test_interface_change_keeps_call_flow_ids_and_historical_snapshot() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, response = interaction_record()
    assert isinstance(response.result, DesignInteractionProposal)
    candidate: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    call: Relationship = next(
        item for item in candidate.relationships if item.kind == RelationshipKind.INTERACTION
    )
    assert call.semantics.interface_id is not None
    call_view_id: UUID = next(
        view.id
        for view in candidate.views
        if any(edge.relationship_id == call.id for edge in view.edges)
    )
    context: DesignContext = focus_interaction_subject(
        build_context(
            candidate,
            base.pins.requirement_refs[0],
            call_view_id,
            "Change only the interface to HTTPS/8443.",
            design_scope="interactions",
        ),
        call.semantics.interface_id,
    )
    context = with_transport_source(context)
    operation: InterfaceOperation = InterfaceOperation(
        tag="upsert_interface",
        local_key="reference-api",
        existing_ref=alias(context, call.semantics.interface_id),
        name="Справочник HTTPS 8443",
        owner_ref=alias(context, call.target_id),
        protocol="HTTPS",
        port=8443,
        security="TLS mutual authentication",
        evidence=(
            DesignCitation(
                ref=next(
                    item.alias
                    for item in context.aliases
                    if item.ref.kind == SubjectKind.SOURCE
                    and item.ref.id == context.model.sources[-1].id
                ),
                quote=TRANSPORT_QUOTE,
            ),
        ),
    )
    update: DesignResponse = DesignResponse(
        result=DesignInteractionProposal(
            tag="propose_interactions",
            requirement_ref=alias(context, context.requirement_ref.id),
            operations=(operation,),
            rationale=response.result.rationale,
            alternative=response.result.alternative,
            unknown_conditions=(),
        )
    )
    changed: DesignPreview = preview(context, update, uuid4(), JsonArchitectureCodec())
    assert changed.status == "ready", changed.diagnostics
    assert changed.candidate is not None
    source: DraftDiagramSource = DraftDiagramSource(version=3, digest="c" * 64)
    current: ModelInteractions = model_interactions(
        changed.candidate, source, record.view.task_id, "c" * 64, "Черновик №3"
    )
    old: ModelInteractions = model_interactions(
        candidate, source, record.view.task_id, "b" * 64, "Черновик №2"
    )
    assert current.interactions[0].id == call.id
    assert current.interactions[0].interface is not None
    assert current.interactions[0].interface.id == call.semantics.interface_id
    assert current.interactions[0].port == "8443"
    assert context.model.sources[-1].id in current.interactions[0].interface.provenance.source_ids
    assert old.interactions[0].port == "443"
    assert current.interactions[0].flows[0].id == REFERENCE_FLOW
    assert current.interactions[0].flows[0].interface is not None
    assert current.interactions[0].flows[0].interface.name == "Справочник HTTPS 8443"
    assert changed.candidate.relationships == candidate.relationships
    discussion: ModelDataDiscussion = interaction_discussion(
        current,
        model_data(changed.candidate, source, record.view.task_id, "c" * 64, "Черновик №3"),
        ModelDataSubject(
            kind="model_data",
            source=source,
            subject_id=call.id,
            view_id=call_view_id,
            design_scope="interactions",
        ),
        tuple(pin for pin in changed.candidate.sources if isinstance(pin, SourcePin)),
        next(view for view in candidate.views if view.id == call_view_id),
    )
    assert discussion.interactions == current.interactions
    assert discussion.flows == current.interactions[0].flows
    assert discussion.design_scope == "interactions"
    assert context.model.sources[-1].id in {pin.id for pin in discussion.sources}


def test_unrelated_data_flow_cannot_be_attached_to_a_call() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    context: DesignContext
    response: DesignResponse
    record, base, context, response = interaction_record()
    assert isinstance(response.result, DesignInteractionProposal)
    unrelated: UUID = uuid4()
    model: ArchitectureModel = replace(
        base.model,
        relationships=(
            *base.model.relationships,
            replace(base.model.relationships[0], id=unrelated, target_id=base.model.objects[2].id),
        ),
    )
    context = build_context(
        model,
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="interactions",
    )
    result: DesignInteractionProposal = response.result
    operation: InteractionOperation = next(
        item for item in result.operations if isinstance(item, InteractionOperation)
    )
    altered: InteractionOperation = InteractionOperation.model_validate(
        operation.model_dump() | {"flow_refs": [alias(context, unrelated)]}
    )
    invalid: DesignResponse = DesignResponse(
        result=DesignInteractionProposal.model_validate(
            result.model_dump()
            | {"operations": [result.operations[0].model_dump(), altered.model_dump()]}
        )
    )
    with pytest.raises(EvidenceValidationFailure, match="flow_endpoints_do_not_match_call"):
        validate_design(invalid, context)
    assert record.view.status == "ready"


@pytest.mark.parametrize("defect", ["source", "scope", "basis", "quote"])
def test_exception_without_its_exact_verified_source_and_relevant_scope_blocks_candidate(
    defect: str,
) -> None:
    context: DesignContext
    response: DesignResponse
    _, _, context, response = interaction_record()
    assert isinstance(response.result, DesignInteractionProposal)
    original: SourcePin = next(pin for pin in context.model.sources if isinstance(pin, SourcePin))
    pin: SourcePin = replace(original, id=uuid4(), quote=EXCEPTION_QUOTE)
    receiver: UUID = context.model.objects[1].id
    exception: RuleException = RuleException(uuid4(), (receiver,), EXCEPTION_BASIS, EXCEPTION_TEXT)
    rule: ArchitectureRule = ArchitectureRule(
        uuid4(),
        1,
        "L-1",
        "Use approved TLS.",
        "Transport rule",
        True,
        exceptions=(exception,),
        evidence=(pin,),
    )
    model: ArchitectureModel = replace(
        context.model, sources=(*context.model.sources, pin), rules=(rule,)
    )
    context = build_context(
        model,
        context.requirement_ref,
        context.view_id,
        context.request_text,
        design_scope="interactions",
    )
    use: DesignExceptionUse = DesignExceptionUse(
        rule_ref=alias(context, rule.id),
        exception_id=exception.id,
        scope_refs=(alias(context, receiver),),
        source_ref=next(
            item.alias
            for item in context.aliases
            if item.ref.kind == SubjectKind.SOURCE and item.ref.id == pin.id
        ),
        quote=EXCEPTION_QUOTE,
    )
    valid: DesignResponse = DesignResponse(
        result=DesignInteractionProposal.model_validate(
            response.result.model_dump() | {"exception_uses": [use.model_dump()]}
        )
    )
    validate_design(valid, context)
    altered: DesignResponse = valid
    if defect == "source":
        changed_model: ArchitectureModel = replace(
            model,
            sources=tuple(
                replace(item, evidence_status=EvidenceStatus.UNVERIFIED)
                if isinstance(item, SourcePin) and item.id == pin.id
                else item
                for item in model.sources
            ),
        )
        context = build_context(
            changed_model,
            context.requirement_ref,
            context.view_id,
            context.request_text,
            design_scope="interactions",
        )
    elif defect == "scope":
        use = DesignExceptionUse.model_validate(
            use.model_dump() | {"scope_refs": [alias(context, model.objects[2].id)]}
        )
    elif defect == "basis":
        rule = replace(rule, exceptions=(replace(exception, basis="Unsupported permission"),))
        context = build_context(
            replace(model, rules=(rule,)),
            context.requirement_ref,
            context.view_id,
            context.request_text,
            design_scope="interactions",
        )
    else:
        use = DesignExceptionUse.model_validate(use.model_dump() | {"quote": EXCEPTION_TEXT})
    assert isinstance(valid.result, DesignInteractionProposal)
    altered = DesignResponse(
        result=DesignInteractionProposal.model_validate(
            valid.result.model_dump() | {"exception_uses": [use.model_dump()]}
        )
    )
    stopped: DesignPreview = preview(context, altered, uuid4(), JsonArchitectureCodec())
    assert stopped.status == "invalid"
    assert stopped.candidate is None
    assert stopped.diagnostics[0].field.startswith("exception_uses")


def test_interaction_schema_and_actual_context_fit_default_capacity_without_component_or_data_operations() -> (
    None
):
    context: DesignContext
    _, _, context, _ = interaction_record()
    profile: ModelProfile = ModelProfile(
        "configured-default", StructuredMode.NATIVE_JSON_SCHEMA, 12288, 6912, 256
    )
    bounded: ModelProfile = design_profile(context, profile)
    request: StructuredRequest = StructuredRequest(design_messages(context), bounded)
    estimate: int = LangChainTokenCounter(2).count(
        token_messages(
            render_messages(request, InteractionDesignResponse, include_native_schema=True)
        )
    )
    assert estimate <= profile.context_window - bounded.output_limit - profile.service_tokens
    assert bounded.context_window == 12288
    assert bounded.output_limit == 3072
    assert profile.output_limit == 6912
    definitions: JsonValue = InteractionDesignResponse.model_json_schema()["$defs"]
    assert isinstance(definitions, dict)
    assert "DataSetOperation" not in definitions
    assert "CreateInternalComponent" not in definitions


def with_transport_source(context: DesignContext) -> DesignContext:
    original: SourcePin = next(pin for pin in context.model.sources if isinstance(pin, SourcePin))
    pin: SourcePin = replace(
        original,
        id=evidence_identity(
            original.document_id,
            original.version_id,
            original.sha256,
            original.fragment_id,
            original.locator,
            TRANSPORT_QUOTE,
        ),
        quote=TRANSPORT_QUOTE,
    )
    return focus_interaction_subject(
        build_context(
            replace(context.model, sources=(*context.model.sources, pin)),
            context.requirement_ref,
            context.view_id,
            context.request_text,
            design_scope="interactions",
        ),
        context.interaction_subject_id,
    )


def test_data_upsert_cannot_leave_a_call_link_with_incompatible_endpoints() -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base, _, _ = interaction_record()
    candidate: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    flow: Relationship = next(item for item in candidate.relationships if item.id == REFERENCE_FLOW)
    unrelated: ArchitectureObject = ArchitectureObject(
        uuid4(), "Unrelated service", ObjectKind.SYSTEM, Provenance("manual", "architect")
    )
    context: DesignContext = build_context(
        replace(candidate, objects=(*candidate.objects, unrelated)),
        base.pins.requirement_refs[0],
        base.model.views[0].id,
        "Change the reference target.",
        design_scope="data_flows",
    )
    response: DesignResponse = DesignResponse(
        result=DesignDataProposal(
            tag="propose_data_flow",
            requirement_ref=alias(context, context.requirement_ref.id),
            operations=(
                DataFlowOperation(
                    tag="upsert_data_flow",
                    local_key="reference",
                    existing_ref=alias(context, flow.id),
                    name=flow.name,
                    source_ref=alias(context, flow.source_id),
                    target_ref=alias(context, unrelated.id),
                    data_refs=tuple(alias(context, item) for item in flow.semantics.data_ids),
                    access_mode="read",
                    periodicity="On change",
                    evidence=(
                        DesignCitation(
                            ref=alias(context, context.requirement_ref.id), quote="Load daily."
                        ),
                    ),
                ),
            ),
            rationale=DesignClaim(
                statement="Change reference target.",
                evidence=(
                    DesignCitation(
                        ref=alias(context, context.requirement_ref.id), quote="Load daily."
                    ),
                ),
            ),
            alternative=DesignAlternative(
                description="Keep the target.",
                consequences="No change.",
                boundaries="Existing data remains.",
                evidence=(
                    DesignCitation(
                        ref=alias(context, context.requirement_ref.id), quote="Load daily."
                    ),
                ),
            ),
            unknown_conditions=(),
        )
    )
    stopped: DesignPreview = preview(context, response, uuid4(), JsonArchitectureCodec())
    assert stopped.status == "invalid"
    assert stopped.candidate is not None
    assert "interaction_endpoints_mismatch" in {item.code for item in stopped.diagnostics}


@pytest.mark.parametrize("repeat_link", [False, True])
def test_existing_mediated_call_can_rebind_interface_without_changing_endpoints(
    repeat_link: bool,
) -> None:
    record: ProposalRecord
    base: VerifiedProposalBase
    response: DesignResponse
    record, base, _, response = interaction_record()
    assert isinstance(response.result, DesignInteractionProposal)
    model: ArchitectureModel = validated_candidate(record, base, JsonArchitectureCodec())
    call: Relationship = next(
        item for item in model.relationships if item.kind == RelationshipKind.INTERACTION
    )
    third: ArchitectureObject = ArchitectureObject(
        uuid4(), "Intermediate consumer", ObjectKind.SYSTEM, Provenance("manual", "architect")
    )
    contract: ArchitectureObject = replace(
        next(item for item in model.objects if item.id == call.semantics.interface_id),
        id=uuid4(),
        name="Alternative source interface",
    )
    model = replace(model, objects=(*model.objects, third, contract))
    mediated: Relationship = replace(
        next(item for item in model.relationships if item.id == REFERENCE_FLOW), target_id=third.id
    )
    model = put_flow_in_views(model, mediated, base.model.views[0].id, uuid4())
    context: DesignContext = focus_interaction_subject(
        build_context(
            model,
            base.pins.requirement_refs[0],
            base.model.views[0].id,
            "Rebind only the call interface.",
            design_scope="interactions",
        ),
        call.id,
    )
    operation: InteractionOperation = InteractionOperation(
        tag="upsert_interaction",
        local_key="existing-call",
        existing_ref=alias(context, call.id),
        name=call.name,
        initiator_ref=alias(context, call.source_id),
        receiver_ref=alias(context, call.target_id),
        interface_ref=alias(context, contract.id),
        mode="Synchronous",
        flow_refs=tuple([alias(context, mediated.id)] if repeat_link else []),
        evidence=tuple(response.result.rationale.evidence),
    )
    result: DesignPreview = preview(
        context,
        DesignResponse(
            result=DesignInteractionProposal.model_validate(
                response.result.model_dump() | {"operations": [operation.model_dump()]}
            )
        ),
        uuid4(),
        JsonArchitectureCodec(),
    )
    assert result.status == "ready", result.diagnostics
    assert result.candidate is not None
    assert (
        next(item for item in result.candidate.relationships if item.id == mediated.id) == mediated
    )
    assert (
        next(
            item for item in result.candidate.relationships if item.id == call.id
        ).semantics.interface_id
        == contract.id
    )
