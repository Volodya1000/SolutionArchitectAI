"""Synthetic interaction scenarios exercise calls separately from response data."""

from dataclasses import replace
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid5

from pydantic import TypeAdapter

from backend.test_helpers.data_flows import REFERENCE_FLOW, alias, data_record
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
    DesignDataProposal,
    DesignInteractionProposal,
    DesignResponse,
    InteractionOperation,
    InterfaceOperation,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, SourcePin
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec


def interaction_record(
    basis: tuple[ProposalRecord, VerifiedProposalBase] | None = None,
) -> tuple[ProposalRecord, VerifiedProposalBase, DesignContext, DesignResponse]:
    original: ProposalRecord
    verified: VerifiedProposalBase
    original, verified, previous, data = data_record(basis)
    assert isinstance(data.result, DesignDataProposal)
    model: ArchitectureModel = replace(
        verified.model,
        objects=tuple(
            replace(item, name="Загрузчик" if index == 0 else "Система учёта")
            if index < 2
            else item
            for index, item in enumerate(verified.model.objects)
        ),
    )
    context: DesignContext = build_context(
        model,
        previous.requirement_ref,
        previous.view_id,
        "Call the accounting source over HTTPS/443 and retain response direction.",
        design_scope="interactions",
    )
    response: DesignResponse = DesignResponse(
        result=DesignInteractionProposal(
            tag="propose_interactions",
            requirement_ref=alias(context, context.requirement_ref.id),
            operations=(
                InterfaceOperation(
                    tag="upsert_interface",
                    local_key="reference-api",
                    name="Справочник HTTPS",
                    owner_ref=alias(context, model.objects[1].id),
                    protocol="HTTPS",
                    port=443,
                    security="TLS",
                    evidence=tuple(data.result.rationale.evidence),
                ),
                InteractionOperation(
                    tag="upsert_interaction",
                    local_key="reference-call",
                    name="Получить справочник",
                    initiator_ref=alias(context, model.objects[0].id),
                    receiver_ref=alias(context, model.objects[1].id),
                    interface_ref="reference-api",
                    mode="Синхронный запрос и ответ",
                    flow_refs=(alias(context, REFERENCE_FLOW),),
                    evidence=tuple(data.result.rationale.evidence),
                ),
            ),
            rationale=data.result.rationale,
            alternative=data.result.alternative,
            unknown_conditions=(),
        )
    )
    return frozen_interaction_record(original, verified, context, response)


def frozen_interaction_record(
    original: ProposalRecord,
    verified: VerifiedProposalBase,
    context: DesignContext,
    response: DesignResponse,
) -> tuple[ProposalRecord, VerifiedProposalBase, DesignContext, DesignResponse]:
    model: ArchitectureModel = context.model
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    digest: str = sha256(codec.encode(model).encode()).hexdigest()
    pins: ProposalBasePins = replace(verified.pins, digest=digest)
    pins_json: str = TypeAdapter(ProposalBasePins).dump_json(pins).decode()
    command: StartProposal = StartProposal.model_validate(
        original.command.model_dump()
        | {
            "design_scope": "interactions",
            "request_text": context.request_text,
            "expected_digest": digest,
        }
    )
    initial: ProposalView = ProposalView.model_validate(
        running_record(original).view.model_dump()
        | {
            "status": "running",
            "design_scope": "interactions",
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


def corporate_interaction_model(base: ArchitectureModel) -> ArchitectureModel:
    """Independent 11-group/35-clause source-backed budget fixture, never an oracle."""
    original: SourcePin = next(pin for pin in base.sources if isinstance(pin, SourcePin))
    clauses: tuple[str, ...] = (
        "Authenticate each caller before returning protected business data.",
        "Encrypt network transport and verify the remote certificate chain.",
        "Authorize every request against the assigned recipient and role.",
        "Record access decisions without writing financial payloads into logs.",
        "Store service credentials in the configured server secret store.",
        "Grant only the interface permissions required by the documented owner.",
        "Preserve business message identity across bounded transport retries.",
        "Reject duplicate deliveries without duplicating stored business facts.",
        "Separate network failures from application validation failures.",
        "Document each persistent data owner and the responsible service team.",
        "Restrict interface exposure to its explicitly configured network port.",
        "Use the approved gateway for external service integrations.",
        "Check retention cleanup before admitting requests after recovery.",
        "Express daily schedules in UTC with an explicit readiness condition.",
        "Keep independent business flows separately identifiable in history.",
        "Capture the exact source revision supporting each approved exception.",
        "Limit an exception to its explicitly declared systems and interfaces.",
        "Require architect review when mandatory applicability is unresolved.",
        "Keep callers distinct from senders of data returned by an interface.",
        "Associate each response flow with its initiating interaction identity.",
        "Document the transport protocol and its operational execution mode.",
        "Retain source and target identity during a protocol-only revision.",
        "Require a documented owner for every corporate interface.",
        "Preserve independent shared platform assets during local changes.",
        "Keep immutable historical architecture snapshots available for audit.",
        "Do not publish an unaccepted architecture proposal automatically.",
        "Bind acceptance to the exact reviewed candidate and base revision.",
        "Make operation retries return the previous durable receipt.",
        "Prevent one task from reading another task's private candidate.",
        "Reject stale candidates after their source model has changed.",
        "Render call arrows in the direction of the initiating request.",
        "Render data arrows in the direction of the transferred data.",
        "Keep row and diagram navigation on one selected model snapshot.",
        "Expose technical identifiers only in technical detail sections.",
        "Keep downloaded reports pinned to their requested immutable snapshot.",
    )
    codes: tuple[str, ...] = (
        *(f"SEC-{index:02d}" for index in range(1, 9)),
        "ARCH-01",
        "ARCH-02",
        "VIEW-01",
    )
    rules: list[ArchitectureRule] = []
    sources: list[SourcePin] = []
    position: int = 0
    for index, code in enumerate(codes):
        count: int = 4 if index < 2 else 3
        text: str = "\n".join(clauses[position : position + count])
        position += count
        pin: SourcePin = replace(
            original,
            id=evidence_identity(
                original.document_id,
                original.version_id,
                original.sha256,
                original.fragment_id,
                original.locator,
                text,
            ),
            quote=text,
        )
        sources.append(pin)
        rules.append(
            ArchitectureRule(
                uuid5(NAMESPACE_URL, f"budget-rule/{code}"),
                1,
                code,
                text,
                f"Corporate group {code}.",
                True,
                evidence=(pin,),
            )
        )
    systems: tuple[ArchitectureObject, ...] = tuple(
        ArchitectureObject(
            uuid5(NAMESPACE_URL, f"budget-service/{index}"),
            f"Corporate service {index}",
            ObjectKind.SYSTEM,
            Provenance(
                "manual",
                "architect",
                source_ids=(sources[index % len(sources)].id,),
                basis=(
                    f"Owned corporate service {index}; transport, access and support constraints are documented in the frozen catalogue.",
                ),
            ),
        )
        for index in range(1, 13)
    )
    return replace(
        base,
        objects=(*base.objects, *systems),
        rules=tuple(rules),
        sources=(*base.sources, *sources),
    )
