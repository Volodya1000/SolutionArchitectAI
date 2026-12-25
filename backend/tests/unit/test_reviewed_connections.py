"""A read already returns data on every leg, including after an architect's correction."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Final
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from backend.test_helpers.saved_conflict_case import conflict_budget, conflict_generator
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.initial.candidate import (
    allocate,
    initial_preview,
)
from solution_architect_ai.application.internal.architecture.initial.connection_evidence import (
    proven_connections,
)
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.initial.validation import (
    validate_response,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    previous_design,
    require_replaceable,
)
from solution_architect_ai.application.internal.architecture.serialization import digest_text
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.design_routes import (
    Route,
    RoutedPacket,
    RoutedResponse,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.first_design_prompt import first_messages
from solution_architect_ai.application.internal.validation.structured_response_validator import (
    validate_value,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignItem,
    FirstDesign,
    FirstDesignBasis,
    FirstReview,
    PriorDesign,
    ProvenConnection,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.fake_llm.initial import initial_answer

SHARED: Final[str] = (
    "R-01. Экран запрашивает расписание каталога через сервис. "
    "ОБА вызова синхронные, GET /halls/17/hours по HTTPS, порт 443, без авторизации."
)
DIRECTED: Final[str] = (
    "R-01. ОБА вызова синхронные, без авторизации. "
    "Экран → Сервис расписания: GET /halls/17/hours по HTTPS, порт 8443. "
    "Сервис расписания → Каталог музея: GET /halls/17/hours по HTTPS, порт 443."
)


def call_context(
    contract: str, *, payload: str = "R-02. Показать расписание."
) -> FirstDesignContext:
    base: ArchitectureModel = pinned_boundary_model(uuid4())
    assert base.analysis
    first: Requirement = replace(base.requirements[0], id=uuid4())
    data: SourcePin = replace(
        first.evidence[0],
        id=uuid4(),
        version_id=uuid4(),
        quote=payload,
        sha256=digest_text(contract),
    )
    api: SourcePin = replace(data, id=uuid4(), quote=contract)
    # Active alias R2 and the public R-01 deliberately differ.
    second: Requirement = replace(
        first, id=uuid4(), original_text=contract, normalized_text=contract, evidence=(api,)
    )
    return first_context(
        replace(
            base,
            sources=(data, api),
            rules=(),
            requirements=(
                replace(
                    first,
                    code="R-02",
                    original_text=payload,
                    normalized_text=payload,
                    evidence=(data,),
                ),
                second,
            ),
            analysis=replace(
                base.analysis,
                completed_at=datetime.now(UTC),
                run_id=uuid4(),
                digest=digest_text(contract),
                requirement_refs=(EntityRevision(first.id, 1), EntityRevision(second.id, 1)),
                sources=(data, api),
            ),
        )
    )


def request(path: tuple[str, ...], name: str, *, ref: str = "R2") -> Route:
    return Route(
        key=name,
        name="Возвращает расписание " + name,
        purpose="Проверяет состав данных и передаёт ответ.",
        refs=("R1",),
        call_path=path,
        operation="read",
        data=("document",),
        query_inputs=(),
        invocation=DesignItem(
            key="ask_" + name,
            name="Запрашивает расписание " + name,
            purpose="Показать часы работы.",
            refs=(ref,),
        ),
    )


def project(*routes: Route) -> RoutedPacket:
    packet: RoutedPacket = RoutedPacket.model_validate(initial_answer(routed=True)["result"])
    names: dict[str, str] = {
        "operator": "Экран",
        "intake": "Сервис расписания",
        "archive": "Каталог музея",
    }
    return packet.model_copy(
        update={
            "participants": tuple(
                p.model_copy(update={"name": names[p.key]}) for p in packet.participants
            ),
            "datasets": (
                packet.datasets[0].model_copy(update={"owner": "archive", "storage": None}),
            ),
            "routes": routes,
            "assumptions": (),
        }
    )


def candidate(
    model: ArchitectureModel, packet: RoutedPacket, previous: PriorDesign | None = None
) -> ArchitectureModel:
    assert model.analysis
    context: FirstDesignContext = first_context(model, previous=previous)
    validate_response(RoutedResponse(result=packet), context)
    design: FirstDesign = packet.design()
    review: FirstReview = FirstReview(
        design=design,
        author_id=uuid4(),
        selection=None,
        edited=(),
        connections=proven_connections(context, design),
    )
    namespace: UUID = uuid4()
    view: ProposalView = ProposalView(
        proposal_id=namespace,
        message_id=namespace,
        task_id=model.scope.task_id if model.scope else uuid4(),
        chat_id=uuid4(),
        design_scope="initial_architecture",
        parent_proposal_id=None,
        request_text="Проект",
        status=ProposalStatus.RUNNING,
        base_version=1,
        base_digest="a" * 64,
        base_head="b" * 40,
        observed_head="b" * 40,
        input_digest=context.input_digest,
        requirement=FirstDesignBasis(
            run_id=model.analysis.run_id,
            cycle=model.analysis.cycle,
            resume_version=model.analysis.resume_version,
            digest=model.analysis.digest,
            namespace=namespace,
            title="Проект",
            previous=previous,
        ),
        view_id=allocate(namespace, "view"),
        author_name="Архитектор",
        created_at=datetime.now(UTC),
    )
    preview: DesignPreview = initial_preview(context, view, review, JsonArchitectureCodec())
    assert preview.status == "ready", preview.diagnostics
    assert preview.candidate
    require_replaceable(preview.candidate)
    return preview.candidate


def test_full_replacement_obeys_current_ports_and_preserves_the_comparison() -> None:
    original: ArchitectureModel = call_context(SHARED).model
    route: RoutedPacket = project(request(("operator", "intake", "archive"), "outbound"))
    initial: ArchitectureModel = candidate(original, route)
    change: PriorDesign = previous_design(initial, "Проверять поля ответа", "proposal")
    split: RoutedPacket = project(
        request(("operator", "intake"), "display"), request(("intake", "archive"), "lookup")
    )
    corrected: ArchitectureModel = candidate(original, split, change)
    prior: PriorDesign = previous_design(corrected, "Обновить по новому документу", "draft")
    current: ArchitectureModel = call_context(DIRECTED).model
    updated: ArchitectureModel = replace(
        corrected,
        analysis=current.analysis,
        sources=(*corrected.sources, *current.sources),
        requirements=(*corrected.requirements, *current.requirements),
    )
    rebuilt: ArchitectureModel = candidate(updated, route, prior)
    result: PriorDesign = previous_design(rebuilt, "Сравнить", "proposal")
    for version in (change, prior):
        assert len(version.links) == 4
        assert [(c.source, c.target, c.transport.port) for c in version.links if c.transport] == [
            ("Экран", "Сервис расписания", "443"),
            ("Сервис расписания", "Каталог музея", "443"),
        ]
    assert len(result.links) == 4
    assert [(c.source, c.target, c.transport.port) for c in result.links if c.transport] == [
        ("Экран", "Сервис расписания", "8443"),
        ("Сервис расписания", "Каталог музея", "443"),
    ]
    assert {c.id for c in corrected.relationships}.isdisjoint(c.id for c in rebuilt.relationships)


class RecordedReplies:
    def __init__(self, *packets: RoutedPacket) -> None:
        self.replies: list[str] = [RoutedResponse(result=p).model_dump_json() for p in packets]

    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        return StructuredResponse(self.replies.pop(0), "stop")


@pytest.mark.anyio
async def test_duplicate_route_triggers_a_correction_before_a_proposal_is_returned() -> None:
    context: FirstDesignContext = call_context(SHARED)
    outbound: Route = request(("operator", "intake", "archive"), "outbound")
    reverse: Route = request(("archive", "intake", "operator"), "back")
    replies: RecordedReplies = RecordedReplies(project(outbound, reverse), project(outbound))
    agent: ArchitectureDesignAgent = ArchitectureDesignAgent(conflict_generator(replies))
    profile: ModelProfile = ModelProfile("test", StructuredMode.JSON_TEXT, 1048576, 16384, 512)
    budget: ExecutionBudget = replace(conflict_budget(), correction_retries=1)
    response: RoutedResponse = await agent.first_design(context, profile, budget)
    assert (budget.requests, budget.corrections) == (2, 1)
    assert response.result == project(outbound)


@pytest.mark.parametrize("contract", [SHARED, DIRECTED])
@pytest.mark.parametrize(
    ("reverse_ref", "reason"), [("R2", "paired_call_count"), ("R1", "mirrored_read")]
)
def test_read_and_its_mirror_request_a_retry_even_if_return_cites_a_different_requirement(
    contract: str, reverse_ref: str, reason: str
) -> None:
    context: FirstDesignContext = call_context(contract)
    answer: RoutedResponse = RoutedResponse(
        result=project(
            request(("operator", "intake", "archive"), "outbound"),
            request(("archive", "intake", "operator"), "back", ref=reverse_ref),
        )
    )
    with pytest.raises(StructuredGenerationFailure) as failed:
        validate_value(answer, lambda value: validate_response(value, context))
    assert failed.value.reason == StructuredErrorCode.EVIDENCE_INVALID
    assert failed.value.retryable
    assert failed.value.safe_detail == reason
    assert failed.value.diagnostic
    assert failed.value.diagnostic.isascii()
    assert "R2" in failed.value.diagnostic
    assert failed.value.payload_json == answer.model_dump_json()


def test_invocation_citations_are_required_even_if_a_route_already_cites_the_pair() -> None:
    context: FirstDesignContext = call_context(SHARED)
    route: Route = request(("operator", "intake", "archive"), "get", ref="R1")
    answer: RoutedResponse = RoutedResponse(
        result=project(route.model_copy(update={"refs": ("R1", "R2")}))
    )
    with pytest.raises(StructuredGenerationFailure) as failed:
        validate_value(answer, lambda value: validate_response(value, context))
    assert failed.value.safe_detail == "paired_call_count"


def test_turning_a_single_read_result_into_the_second_call_is_not_a_valid_pair() -> None:
    context: FirstDesignContext = call_context(SHARED)
    answer: RoutedResponse = RoutedResponse(
        result=project(
            request(("operator", "intake"), "outbound"),
            request(("intake", "operator"), "back"),
        )
    )
    with pytest.raises(StructuredGenerationFailure) as failed:
        validate_value(answer, lambda value: validate_response(value, context))
    assert failed.value.safe_detail == "mirrored_read"


def test_conflicting_shared_and_directed_settings_require_clarification() -> None:
    context: FirstDesignContext = call_context(
        SHARED + " Экран → Сервис расписания: GET /halls/17/hours по HTTPS, порт 8443."
    )
    answer: RoutedResponse = RoutedResponse(
        result=project(request(("operator", "intake", "archive"), "outbound"))
    )
    with pytest.raises(StructuredGenerationFailure) as failed:
        validate_value(answer, lambda value: validate_response(value, context))
    assert failed.value.safe_detail == "ambiguous_call_contract"


@pytest.mark.parametrize(("contract", "screen_port"), [(SHARED, 443), (DIRECTED, 8443)])
def test_a_third_independently_grounded_call_neither_erases_nor_inherits_a_pair_contract(
    contract: str, screen_port: int
) -> None:
    context: FirstDesignContext = call_context(contract)
    packet: RoutedPacket = project(
        request(("operator", "intake", "archive"), "outbound"),
        request(("operator", "archive"), "separate", ref="R1"),
    )
    validate_response(RoutedResponse(result=packet), context)
    connections: tuple[ProvenConnection, ...] = proven_connections(context, packet.design())
    assert [(c.call_key, c.ref, c.protocol, c.port, c.mode, c.security) for c in connections] == [
        ("ask_outbound", "R2", "HTTPS", screen_port, "Синхронный", "Без авторизации"),
        ("ask_outbound_2", "R2", "HTTPS", 443, "Синхронный", "Без авторизации"),
    ]


def test_two_individually_named_hops_preserve_both_call_and_return_directions() -> None:
    context: FirstDesignContext = call_context(DIRECTED)
    packet: RoutedPacket = project(
        request(("operator", "intake"), "display"),
        request(("intake", "archive"), "lookup"),
    )
    validate_response(RoutedResponse(result=packet), context)
    design: FirstDesign = packet.design()
    assert [(c.key, c.caller, c.target) for c in design.calls] == [
        ("ask_display", "operator", "intake"),
        ("ask_lookup", "intake", "archive"),
    ]
    assert [(f.call, f.source, f.target, f.data) for f in design.flows] == [
        ("ask_display", "intake", "operator", ("document",)),
        ("ask_lookup", "archive", "intake", ("document",)),
    ]
    payload: object = json.loads(first_messages(context)[1].content)
    assert isinstance(payload, dict)
    assert payload["paired_call_refs"] == ["R2"]
    assert [(c.call_key, c.endpoint, c.port) for c in proven_connections(context, design)] == [
        ("ask_display", "GET /halls/17/hours", 8443),
        ("ask_lookup", "GET /halls/17/hours", 443),
    ]


@pytest.mark.parametrize(
    ("contract", "service"),
    [
        (DIRECTED.replace("Сервис ", "Сервис\u00a0"), "Сервис расписания"),
        (DIRECTED, "Сервис  расписания"),
        (DIRECTED.replace("Сервис расписания", "Сервис «Часы»"), "Сервис «Часы»"),
        (
            DIRECTED.replace(". Экран", ".\n- Экран").replace(". Сервис", ".\n- Сервис"),
            "Сервис расписания",
        ),
    ],
)
def test_directed_endpoints_retain_ports_and_source_despite_layout(
    contract: str, service: str
) -> None:
    context: FirstDesignContext = call_context(contract)
    packet: RoutedPacket = project(request(("operator", "intake", "archive"), "read"))
    packet = packet.model_copy(
        update={
            "participants": tuple(
                p.model_copy(update={"name": service}) if p.key == "intake" else p
                for p in packet.participants
            )
        }
    )
    validate_response(RoutedResponse(result=packet), context)
    assert [
        (c.call_key, c.ref, c.endpoint, c.port, c.quote)
        for c in proven_connections(context, packet.design())
    ] == [
        ("ask_read", "R2", "GET /halls/17/hours", 8443, contract),
        ("ask_read_2", "R2", "GET /halls/17/hours", 443, contract),
    ]


@pytest.mark.parametrize(
    ("second_hop", "field"),
    [
        (request(("intake", "archive"), "read", ref="R1"), "invocation.refs"),
        (request(("archive", "intake"), "read"), "call_path"),
        (request(("operator", "archive"), "read"), "call_path"),
    ],
)
def test_correction_locates_the_missing_second_hop_or_its_evidence(
    second_hop: Route, field: str
) -> None:
    context: FirstDesignContext = call_context(DIRECTED)
    packet: RoutedPacket = project(request(("operator", "intake"), "display"), second_hop)
    with pytest.raises(EvidenceValidationFailure) as failed:
        validate_response(RoutedResponse(result=packet), context)
    assert failed.value.rule == "missing_explicit_call"
    assert failed.value.field_path == f"directed_calls[1].{field}"
    assert "R2" in failed.value.feedback
    assert failed.value.feedback.isascii()


def test_a_similar_old_participant_name_must_be_corrected_against_the_current_contract() -> None:
    context: FirstDesignContext = call_context(DIRECTED)
    route: RoutedPacket = project(request(("operator", "intake", "archive"), "outbound"))
    prior: str = "Каталог музейных экспонатов"
    old: RoutedPacket = route.model_copy(
        update={
            "participants": tuple(
                p.model_copy(update={"name": prior}) if p.key == "archive" else p
                for p in route.participants
            )
        }
    )
    previous: PriorDesign = previous_design(
        candidate(call_context(SHARED).model, old), "Обновить по BRD v2", "draft"
    )
    active: FirstDesignContext = first_context(context.model, previous=previous)
    with pytest.raises(EvidenceValidationFailure) as failed:
        validate_response(RoutedResponse(result=old), active)
    assert failed.value.rule == "missing_explicit_call"
    assert failed.value.field_path == "directed_calls[1].receiver"
    assert "R2" in failed.value.feedback
    assert prior not in failed.value.feedback
    assert failed.value.feedback.isascii()
    with pytest.raises(StructuredGenerationFailure) as invalid:
        validate_value(RoutedResponse(result=old), lambda value: validate_response(value, active))
    assert invalid.value.safe_reason == (
        "evidence_invalid missing_explicit_call directed_calls[1].receiver"
    )
    assert prior not in invalid.value.safe_reason


def test_revision_supplies_current_participant_keys_shared_by_both_required_hops() -> None:
    context: FirstDesignContext = call_context(DIRECTED)
    packet: RoutedPacket = project(request(("operator", "intake", "archive"), "outbound"))
    renamed: RoutedPacket = packet.model_copy(
        update={
            "participants": tuple(
                p.model_copy(update={"name": "Экран посетителя"}) if p.key == "operator" else p
                for p in packet.participants
            )
        }
    )
    previous: PriorDesign = previous_design(
        candidate(call_context(SHARED).model, renamed), "Обновить по BRD v2", "draft"
    )
    active: FirstDesignContext = first_context(context.model, previous=previous)
    payload: object = json.loads(first_messages(active)[1].content)
    assert isinstance(payload, dict)
    assert payload["call_bindings"] == {
        "participants": [
            {"key": "api_1", "name": "Экран"},
            {"key": "api_2", "name": "Сервис расписания"},
            {"key": "api_3", "name": "Каталог музея"},
        ],
        "hops": [
            {"call_path": ["api_1", "api_2"], "invocation": {"refs": ["R2"]}},
            {"call_path": ["api_2", "api_3"], "invocation": {"refs": ["R2"]}},
        ],
    }
    assert "Экран посетителя" in json.dumps(payload["previous_design"], ensure_ascii=False)


def test_an_inferred_shared_call_never_creates_an_explicit_route() -> None:
    payload: object = json.loads(first_messages(call_context(SHARED))[1].content)
    assert isinstance(payload, dict)
    assert "call_bindings" not in payload


@pytest.mark.parametrize(
    "path", ["meeting-name", "directed_calls[1].caller\nsecret", "directed_calls[1].name"]
)
def test_binding_diagnostics_never_publish_untrusted_field_names(path: str) -> None:
    failure: EvidenceValidationFailure = EvidenceValidationFailure(
        path, "private source", rule="missing_explicit_call"
    )
    assert failure.safe_rule == "missing_explicit_call"


def test_independently_documented_reverse_api_is_not_a_reply() -> None:
    context: FirstDesignContext = call_context(
        SHARED, payload="R-02. Каталог музея → Сервис расписания: GET /check по HTTPS, порт 9443."
    )
    packet: RoutedPacket = project(
        request(("operator", "intake", "archive"), "outbound"),
        request(("archive", "intake"), "other", ref="R1"),
    )
    validate_response(RoutedResponse(result=packet), context)
    assert [(c.call_key, c.port) for c in proven_connections(context, packet.design())] == [
        ("ask_outbound", 443),
        ("ask_outbound_2", 443),
        ("ask_other", 9443),
    ]


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        (request(("archive", "intake"), "back", ref="R1"), "mirrored_read"),
        (request(("operator", "intake"), "repeat"), "ambiguous_call_contract"),
    ],
)
def test_individual_api_contracts_also_reject_reverse_reads_and_ambiguous_ports(
    extra: Route, reason: str
) -> None:
    contract: str = DIRECTED.replace("ОБА вызова синхронные, без авторизации. ", "")
    context: FirstDesignContext = call_context(contract)
    packet: RoutedPacket = project(request(("operator", "intake", "archive"), "read"), extra)
    with pytest.raises(EvidenceValidationFailure) as failed:
        validate_response(RoutedResponse(result=packet), context)
    assert failed.value.rule == reason


def test_protocol_alone_does_not_fill_other_fields_on_either_call() -> None:
    contract: str = "Both calls use HTTPS."
    context: FirstDesignContext = call_context(contract)
    packet: RoutedPacket = project(request(("operator", "intake", "archive"), "outbound"))
    validate_response(RoutedResponse(result=packet), context)
    assert proven_connections(context, packet.design()) == (
        ProvenConnection(call_key="ask_outbound", ref="R2", quote=contract, protocol="HTTPS"),
        ProvenConnection(call_key="ask_outbound_2", ref="R2", quote=contract, protocol="HTTPS"),
    )


@pytest.mark.parametrize(
    "text",
    [
        "Например, ОБА вызова по HTTPS.",
        "ОБА вызова не используют HTTPS.",
        "ОБА вызова по HTTP запрещены.",
        "Both calls over HTTP are prohibited.",
        "ОБА вызова: HTTP или HTTPS?",
        "ОБА вызова завершены.",
        "All calls are synchronous.",
    ],
)
def test_ambiguous_or_open_ended_statements_do_not_impose_a_pair(text: str) -> None:
    context: FirstDesignContext = call_context(text)
    packet: RoutedPacket = project(request(("intake", "archive"), "one"))
    validate_response(RoutedResponse(result=packet), context)
    payload: object = json.loads(first_messages(context)[1].content)
    assert isinstance(payload, dict)
    assert "paired_call_refs" not in payload
