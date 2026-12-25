import json
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalBaseChanged,
    ProposalFailure,
)
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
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
    selected_design,
    validate_design,
    validate_response,
)
from solution_architect_ai.application.internal.architecture.proposals.design_revision import (
    previous_design,
    require_replaceable,
)
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    model_interactions,
)
from solution_architect_ai.application.internal.models.design_preview_models import DesignPreview
from solution_architect_ai.application.internal.models.first_design_models import (
    DesignPacket,
    Exchange,
    FirstDesignQuestion,
    FirstDesignResponse,
    Initiation,
)
from solution_architect_ai.application.internal.prompts.first_design_prompt import first_messages
from solution_architect_ai.application.internal.validation.structured_response_validator import (
    validate_value,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.inbound.data_models import InteractionRow
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesign,
    FirstDesignBasis,
    FirstReview,
    FirstSelection,
    ItemEdit,
    PriorDesign,
    ProvenConnection,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalBasis,
    ProposalIdentity,
    ProposalView,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisAnswer, AnalysisQuestion
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel, Attribute
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.fake_llm.initial import initial_answer


def context(quote: str = "Retain sales") -> FirstDesignContext:
    model: ArchitectureModel = pinned_boundary_model(uuid4())
    assert model.analysis
    active: Requirement = model.requirements[0]
    pin: SourcePin = replace(active.evidence[0], quote=quote)
    old: Requirement = replace(
        active,
        id=uuid4(),
        normalized_text="Expired analysis",
        evidence=(replace(pin, id=uuid4(), quote="Expired BRD"),),
    )
    return first_context(
        replace(
            model,
            sources=(pin, *old.evidence),
            rules=tuple(replace(rule, evidence=(pin,)) for rule in model.rules),
            requirements=(old, replace(active, evidence=(pin,))),
            analysis=replace(model.analysis, sources=(pin,), completed_at=datetime.now(UTC)),
        )
    )


def proposal() -> FirstDesign:
    response: FirstDesignResponse = FirstDesignResponse.model_validate(
        initial_answer(), strict=True
    )
    design: FirstDesign | FirstDesignQuestion = response.unpack()
    assert isinstance(design, FirstDesign)
    return design


def two_calls() -> FirstDesign:
    design: FirstDesign = proposal()
    return design.model_copy(
        update={
            "calls": (
                *design.calls,
                design.calls[0].model_copy(
                    update={"key": "audit", "caller": "operator", "target": "intake"}
                ),
            )
        }
    )


def transport_preview() -> tuple[FirstDesignContext, ProposalView, FirstReview, DesignPreview]:
    quote: str = (
        "Приём документов → Архив поручений, синхронно, POST /contracts по HTTPS, "
        "порт 8443, TLS 1.3."
    )
    basis: FirstDesignContext = context(quote)
    design: FirstDesign = proposal()
    review: FirstReview = FirstReview(
        design=design,
        author_id=uuid4(),
        selection=None,
        edited=(),
        connections=proven_connections(basis, design),
    )
    identifier: UUID = uuid4()
    identity: ProposalIdentity = ProposalIdentity(
        proposal_id=identifier,
        message_id=identifier,
        task_id=uuid4(),
        chat_id=uuid4(),
        design_scope="initial_architecture",
        parent_proposal_id=None,
        request_text="Проект",
        author_name="Пользователь",
        created_at=datetime.now(UTC),
    )
    assert basis.model.analysis
    current: FirstDesignBasis = FirstDesignBasis(
        run_id=basis.model.analysis.run_id,
        cycle=0,
        resume_version=0,
        digest=basis.model.analysis.digest,
        namespace=identifier,
        title="Проект",
    )
    view: ProposalView = ProposalView.started(
        identity,
        ProposalBasis(
            base_version=1,
            base_digest="a" * 64,
            base_head="b" * 40,
            observed_head="b" * 40,
            requirement=current,
            view_id=allocate(identifier, "view"),
        ),
        basis.coverage,
        "test",
    )
    preview: DesignPreview = initial_preview(basis, view, review, JsonArchitectureCodec())
    return basis, view, review, preview


def test_rebuild_accepts_bound_interfaces_but_not_an_unrelated_catalogue() -> None:
    first: DesignPreview
    _, _, _, first = transport_preview()
    assert first.candidate
    require_replaceable(first.candidate)
    current: PriorDesign = previous_design(first.candidate, "Пересмотреть вызовы", "draft")
    assert any("8443" in link.contract for link in current.links)
    assert current.replaces_draft
    with pytest.raises(ProposalBaseChanged):
        require_replaceable(replace(first.candidate, selected_object_ids=()))


def test_rebuild_keeps_history_separate_without_orphan_decision_references() -> None:
    view: ProposalView
    review: FirstReview
    before: DesignPreview
    _, view, review, before = transport_preview()
    assert before.candidate
    assert before.candidate.scope
    task_context: tuple[Attribute, ...] = (Attribute("tenant", "Retail"),)
    original: ArchitectureModel = replace(
        before.candidate, scope=replace(before.candidate.scope, context=task_context)
    )
    prior: PriorDesign = previous_design(original, "Проверить новую версию", "draft")
    updated: FirstDesignContext = first_context(original, previous=prior)
    assert isinstance(view.requirement, FirstDesignBasis)
    namespace: UUID = uuid4()
    new_basis: FirstDesignBasis = view.requirement.model_copy(
        update={"namespace": namespace, "previous": prior}
    )
    new_view: ProposalView = view.model_copy(
        update={
            "requirement": new_basis,
            "view_id": allocate(namespace, "view"),
            "proposal_id": namespace,
            "message_id": namespace,
        }
    )
    after: DesignPreview = initial_preview(updated, new_view, review, JsonArchitectureCodec())
    assert after.status == "ready", after.diagnostics
    assert after.candidate
    assert len(after.candidate.decisions) == len(original.decisions)
    assert {d.id for d in original.decisions}.isdisjoint(d.id for d in after.candidate.decisions)
    assert original.views[0].id != after.candidate.views[0].id
    assert after.candidate.scope
    assert after.candidate.scope.context == task_context


def test_first_candidate_binds_accepted_brd_to_the_real_call_matrix() -> None:
    basis: FirstDesignContext
    view: ProposalView
    preview: DesignPreview
    basis, view, _, preview = transport_preview()
    assert basis.model.analysis
    assert preview.status == "ready", preview.diagnostics
    assert preview.candidate
    assert preview.candidate_digest
    source: DraftDiagramSource = DraftDiagramSource(version=2, digest=preview.candidate_digest)
    row: InteractionRow
    (row,) = model_interactions(
        preview.candidate, source, view.task_id, source.digest, "Проект"
    ).interactions
    assert row.interface
    assert row.interface.name == "POST /contracts"
    assert (row.protocol, row.port, row.security, row.mode) == (
        "HTTPS",
        "8443",
        "TLS 1.3",
        "Синхронный",
    )
    assert (row.initiator.name, row.receiver.name) == ("Приём документов", "Архив поручений")
    assert row.interface.owner == row.receiver
    assert row.provenance.source_ids == (basis.model.analysis.sources[0].id,)


def test_common_method_must_be_explicitly_shared() -> None:
    quote: str = (
        "ОБА синхронных вызова используют один и тот же открытый метод "
        "GET /orders/1 по HTTPS через порт 443 без параметров и авторизации."
    )
    assert proven_connections(context(quote), two_calls()) == (
        ProvenConnection(
            call_key="save",
            ref="R1",
            quote=quote,
            endpoint="GET /orders/1",
            protocol="HTTPS",
            port=443,
            mode="Синхронный",
            security="Без авторизации",
        ),
        ProvenConnection(
            call_key="audit",
            ref="R1",
            quote=quote,
            endpoint="GET /orders/1",
            protocol="HTTPS",
            port=443,
            mode="Синхронный",
            security="Без авторизации",
        ),
    )


def test_directed_contracts_in_model_context_keep_exact_endpoints_and_current_pin() -> None:
    quote: str = (
        "R-02. Экран → «База №2»: GET /state по HTTPS, порт 8443. "
        "База №2 → Регистр: GET /status HTTPS, порт 443. "
        "Возможно База №2 → Архив: GET /state HTTPS, порт 9443."
    )
    data: object = json.loads(first_messages(context(quote))[1].content)
    assert isinstance(data, dict)
    assert data["directed_calls"] == [
        {"ref": "R1", "caller": "Экран", "receiver": "База №2"},
        {"ref": "R1", "caller": "База №2", "receiver": "Регистр"},
    ]


def test_common_mode_does_not_spread_an_endpoint_specific_port_to_another_call() -> None:
    design: FirstDesign = two_calls()
    names: dict[str, str] = {
        "operator": "Экран",
        "intake": "Сервис расписания",
        "archive": "Каталог музея",
    }
    design = design.model_copy(
        update={
            "participants": tuple(
                p.model_copy(update={"name": names[p.key]}) for p in design.participants
            )
        }
    )
    quote: str = (
        "ОБА вызова синхронные, без авторизации. "
        "Экран → Сервис расписания: GET /halls/17/hours по HTTPS, порт 8443. "
        "Сервис расписания → Каталог музея: GET /halls/17/hours по HTTPS, порт 443."
    )
    assert proven_connections(context(quote), design) == (
        ProvenConnection(
            call_key="save",
            ref="R1",
            quote=quote,
            endpoint="GET /halls/17/hours",
            protocol="HTTPS",
            port=443,
            mode="Синхронный",
            security="Без авторизации",
        ),
        ProvenConnection(
            call_key="audit",
            ref="R1",
            quote=quote,
            endpoint="GET /halls/17/hours",
            protocol="HTTPS",
            port=8443,
            mode="Синхронный",
            security="Без авторизации",
        ),
    )


def test_distinct_calls_in_one_quote_keep_their_own_transport() -> None:
    save: str = (
        "| Приём документов | Архив поручений | POST /orders | HTTPS | 8443 | TLS 1.3 | async |"
    )
    audit: str = "«Оператор сверки» → «Приём документов» — GET http://example.test:8080/v2/list"
    assert proven_connections(context(f"{save}\n{audit}"), two_calls()) == (
        ProvenConnection(
            call_key="save",
            ref="R1",
            quote=save,
            endpoint="POST /orders",
            protocol="HTTPS",
            port=8443,
            mode="Асинхронный",
            security="TLS 1.3",
        ),
        ProvenConnection(
            call_key="audit",
            ref="R1",
            quote=audit,
            endpoint="GET /v2/list",
            protocol="HTTP",
            port=8080,
        ),
    )


@pytest.mark.parametrize(
    "quote",
    [
        "GET /unrelated HTTPS порт 443",
        "Архив поручений → Приём документов, POST /opposite через порт 8080.",
        "Приём документов → Архив поручений — не использовать HTTP порт 8080.",
        "Приём документов → Архив поручений — порт 65536.",
        "Приём документов → Архив поручений — HTTP или HTTPS.",
        "Приём документов → Архив поручений — порт 443. Приём документов → Архив поручений — порт 8443.",
    ],
)
def test_inapplicable_or_conflicting_quote_cannot_supply_settings(quote: str) -> None:
    assert not proven_connections(context(quote), two_calls())


def test_no_implicit_default_port_or_security() -> None:
    quote: str = "«Приём документов» вызывает «Архив поручений» по HTTPS."
    assert proven_connections(context(quote), two_calls()) == (
        ProvenConnection(call_key="save", ref="R1", quote=quote, protocol="HTTPS"),
    )


@pytest.mark.parametrize("version", ["HTTP/2", "HTTP/3", "HTTP/1.1"])
def test_http_versions_are_not_port_numbers(version: str) -> None:
    quote: str = f"Приём документов → Архив поручений: GET /orders по {version}."
    assert proven_connections(context(quote), two_calls()) == (
        ProvenConnection(
            call_key="save", ref="R1", quote=quote, protocol="HTTP", endpoint="GET /orders"
        ),
    )


def test_paths_and_hostnames_do_not_supply_protocol_mode_or_authentication() -> None:
    quote: str = "Приём документов → Архив поручений: GET https://jwt.example/sync/http/8443"
    assert proven_connections(context(quote), two_calls()) == (
        ProvenConnection(
            call_key="save",
            ref="R1",
            quote=quote,
            protocol="HTTPS",
            endpoint="GET /sync/http/8443",
        ),
    )


def test_first_design_excludes_historical_requirements() -> None:
    basis: FirstDesignContext = context()
    assert "Expired" not in basis.manifest_json
    assert "Retain sales" in basis.manifest_json
    assert tuple(basis.grounds) == ("R1",)
    validate_design(proposal(), basis)
    with pytest.raises(ProposalBaseChanged):
        first_context(replace(basis.model, requirements=basis.model.requirements[:1]))


@pytest.mark.parametrize(
    "payload",
    [{}, {"result": {}}, {"result": []}, {"result": {"tag": "propose_initial_architecture"}}],
)
def test_empty_design(payload: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        FirstDesignResponse.model_validate(payload, strict=True)


def test_invalid_packets_and_forged_ids() -> None:
    design: FirstDesign = proposal()
    invalid: tuple[dict[str, object], ...] = (
        {"id": str(uuid4())},
        {"key": str(uuid4())},
        {"refs": []},
        {"purpose": " "},
    )
    for fields in invalid:
        with pytest.raises(ValidationError):
            design.system.model_copy(update=fields)
    with pytest.raises(ValidationError):
        design.model_copy(update={"calls": []})


@pytest.mark.parametrize(
    "defect",
    [
        "ref",
        "duplicate",
        "call",
        "flow",
        "owner",
        "storage",
        "data",
        "interaction",
        "existing",
        "assumption",
    ],
)
def test_invalid_graph(defect: str) -> None:
    design: FirstDesign = proposal()
    broken: dict[str, dict[str, object]] = {
        "ref": {"system": design.system.model_copy(update={"refs": ["R2"]})},
        "duplicate": {"participants": design.participants * 2},
        "call": {"calls": [design.calls[0].model_copy(update={"caller": "foreign"})]},
        "flow": {"flows": [design.flows[0].model_copy(update={"target": "document"})]},
        "owner": {"datasets": [design.datasets[0].model_copy(update={"owner": "foreign"})]},
        "storage": {"datasets": [design.datasets[0].model_copy(update={"storage": "operator"})]},
        "data": {"flows": [design.flows[0].model_copy(update={"data": ["system"]})]},
        "interaction": {"flows": [design.flows[0].model_copy(update={"call": "other"})]},
        "existing": {
            "participants": (
                *design.participants[:2],
                design.participants[2].model_copy(
                    update={"origin": "documented_existing", "existence_quote": "Fabricated"}
                ),
            )
        },
        "assumption": {
            "assumptions": [design.assumptions[0].model_copy(update={"depends_on": ["invalid"]})]
        },
    }
    with pytest.raises(EvidenceValidationFailure):
        validate_design(design.model_copy(update=broken[defect]), context())


def test_selection_requires_complete_subgraph_and_explicit_consent() -> None:
    design: FirstDesign = proposal()
    keep: tuple[str, ...] = tuple(i.key for i in design.items() if i.key != "operator")
    selection: FirstSelection = FirstSelection(
        parent_id=uuid4(),
        review_digest="0" * 64,
        keep=keep,
        edits=(ItemEdit(key="intake", name="Приём", purpose="Проверка номера"),),
        consent=(True,),
    )
    selected: FirstDesign = selected_design(design, selection, context())
    assert selected.participants[0].name == "Приём"
    assert selected.participants[0].key == design.participants[0].key
    assert len(selected.participants) == 2
    changes: tuple[dict[str, object], ...] = (
        {"keep": (*keep, "foreign")},
        {"keep": (*keep, "archive")},
        {"keep": tuple(k for k in keep if k != "archive")},
        {"consent": []},
        {"consent": [False]},
    )
    for change in changes:
        with pytest.raises(ProposalFailure):
            selected_design(design, selection.model_copy(update=change), context())


def test_split_condition_is_sent_in_source_order_without_altering_the_registry() -> None:
    basis: FirstDesignContext = context()
    model: ArchitectureModel = basis.model
    assert model.analysis
    active: Requirement = model.requirements[1]
    line: SourcePin = active.evidence[0]
    condition: SourcePin = replace(line, id=uuid4(), quote="Only on weekdays")
    text: str = "Only on weekdays\nRetain sales"
    current: Requirement = replace(
        active, evidence=(line, condition), original_text=text, normalized_text=text
    )
    ordered: FirstDesignContext = first_context(
        replace(
            model,
            requirements=(current,),
            analysis=replace(model.analysis, sources=(line, condition)),
        )
    )
    assert ordered.manifest_json.index("Only on weekdays") < ordered.manifest_json.index(
        "Retain sales"
    )
    assert ordered.model.requirements[0].evidence == (line, condition)


def test_answer_must_ground_an_element_and_survive_selection() -> None:
    base: FirstDesignContext = context()
    current: FirstDesignContext = replace(base, grounds={**base.grounds, "A1": base.grounds["R1"]})
    design: FirstDesign = proposal()
    with pytest.raises(EvidenceValidationFailure, match="A1") as missing:
        validate_design(design, current)
    assert missing.value.rule == "missing_decision A1"
    reviewed: FirstDesign = design.model_copy(
        update={"system": design.system.model_copy(update={"refs": ["R1", "A1"]})}
    )
    validate_design(reviewed, current)


def test_isolated_external_system_is_not_a_route() -> None:
    design: FirstDesign = proposal()
    broken: FirstDesign = design.model_copy(
        update={
            "participants": (
                *design.participants[:2],
                design.participants[2].model_copy(update={"kind": "external"}),
            )
        }
    )
    with pytest.raises(EvidenceValidationFailure, match="operator"):
        validate_design(broken, context())


def test_exchange_keeps_call_direction_independent_of_payload() -> None:
    response: FirstDesignResponse = FirstDesignResponse.model_validate(
        initial_answer(), strict=True
    )
    assert isinstance(response.result, DesignPacket)
    original: Exchange = response.result.exchanges[0]
    assert original.invocation
    request: Initiation = original.invocation.model_copy(update={"initiator": "target"})
    reverse: Exchange = original.model_copy(update={"invocation": request})
    updated: FirstDesign = response.result.model_copy(update={"exchanges": [reverse]}).design()
    validate_design(updated, context())
    assert updated.flows[0].target == updated.calls[0].caller == "archive"
    assert updated.flows[0].source == updated.calls[0].target == "intake"
    assert updated.flows[0].call == updated.calls[0].key
    with pytest.raises(ValidationError, match="explicit initiator"):
        response.result.model_copy(
            update={"exchanges": [original.model_copy(update={"invocation": None})]}
        )


def test_current_decision_is_distinct_from_source_and_replaced_answer() -> None:
    model: ArchitectureModel = context().model
    assert model.analysis
    q: AnalysisQuestion = AnalysisQuestion(
        uuid4(),
        "duration",
        2,
        "How long?",
        "Missing duration",
        "Archive",
        True,
        (model.requirements[-1].id,),
        (),
        status="answered",
    )
    decision: AnalysisAnswer = AnalysisAnswer(
        uuid4(),
        model.analysis.run_id,
        q.id,
        2,
        uuid4(),
        "answer",
        "One week",
        "Audit",
        uuid4(),
        "Architect",
        datetime.now(UTC),
        q.requirement_ids,
    )
    old: AnalysisAnswer = replace(
        decision, question_revision=1, operation_id=uuid4(), text="One month"
    )
    basis: FirstDesignContext = first_context(
        replace(model, analysis=replace(model.analysis, questions=(q,), answers=(old, decision)))
    )
    assert "One month" not in basis.manifest_json
    assert json.loads(first_messages(basis)[1].content)["required_decision_refs"] == ["A1"]
    assert json.loads(first_messages(basis)[1].content)["decisions_by_requirement"] == {
        "R1": ["A1"]
    }
    assert basis.grounds["A1"].evidence.quote == "One week"
    assert basis.grounds["R1"].evidence.quote == "Retain sales"
    assert basis.grounds["A1"].evidence.analysis_ref
    assert basis.grounds["A1"].evidence.analysis_ref.decision_id == decision.decision_id


def test_rendered_order_uses_numeric_document_position_without_renumbering() -> None:
    model: ArchitectureModel = context().model
    assert model.analysis
    active: Requirement = model.requirements[-1]
    pin: SourcePin = active.evidence[0]
    second: SourcePin = replace(
        pin, locator=SourceLocator(LocatorKind.PAGE, 1, 1, path="page/1/line/10")
    )
    first: SourcePin = replace(
        pin,
        locator=SourceLocator(LocatorKind.PAGE, 1, 1, path="page/1/line/2"),
        id=uuid4(),
        quote="Producer",
    )
    producer: Requirement = replace(
        active, id=uuid4(), evidence=(first,), original_text="Producer", normalized_text="Producer"
    )
    basis: FirstDesignContext = first_context(
        replace(
            model,
            requirements=(replace(active, evidence=(second,)), producer),
            analysis=replace(
                model.analysis,
                sources=(second, first),
                requirement_refs=(*model.analysis.requirement_refs, EntityRevision(producer.id, 1)),
            ),
        )
    )
    body: str = first_messages(basis)[1].content
    assert body.index('"R2"') < body.index('"R1"')
    assert basis.grounds["R1"].evidence.quote == "Retain sales"
    assert basis.grounds["R2"].evidence.quote == "Producer"


def test_selection_names_both_ends_of_broken_dependency() -> None:
    design: FirstDesign = proposal()
    selection: FirstSelection = FirstSelection(
        parent_id=uuid4(),
        review_digest="c" * 64,
        keep=tuple(i.key for i in design.items() if i.key != "archive"),
        edits=(),
        consent=(True,),
    )
    with pytest.raises(ProposalFailure, match=r"Передача поручения.*Архив поручений"):
        selected_design(design, selection, context())


def test_only_historical_reviews_allow_normalized_existence_quotes() -> None:
    request: FirstDesignResponse = FirstDesignResponse.model_validate(initial_answer(), strict=True)
    packet: DesignPacket | FirstDesignQuestion = request.result
    assert isinstance(packet, DesignPacket)
    packet = packet.model_copy(
        update={
            "participants": (
                *packet.participants[:2],
                packet.participants[2].model_copy(
                    update={"origin": "documented_existing", "existence_quote": "Retain  sales"}
                ),
            )
        }
    )
    response: FirstDesignResponse = FirstDesignResponse(result=packet)
    basis: FirstDesignContext = context()
    validate_design(packet.design(), basis)
    with pytest.raises(StructuredGenerationFailure) as failed:
        validate_value(response, lambda value: validate_response(value, basis))
    assert failed.value.diagnostic is not None
    assert failed.value.diagnostic.isascii()


@pytest.mark.parametrize("name", ["R-99", "R88", "R-3"])
def test_free_text_cannot_invent_a_requirement_with_valid_structured_refs(name: str) -> None:
    response: FirstDesignResponse = FirstDesignResponse.model_validate(
        initial_answer(), strict=True
    )
    packet: DesignPacket | FirstDesignQuestion = response.result
    assert isinstance(packet, DesignPacket)
    updated: FirstDesignResponse = FirstDesignResponse(
        result=packet.model_copy(update={"rationale": f"Следует из {name}."})
    )
    with pytest.raises(EvidenceValidationFailure, match="requirement_reference"):
        validate_response(updated, context("R-03. See also R-99."))


def test_misspelled_recipient_cannot_silently_drop_an_explicit_endpoint() -> None:
    response: FirstDesignResponse = FirstDesignResponse.model_validate(
        initial_answer(), strict=True
    )
    quote: str = (
        "Вызовы выполняются синхронно. "
        "Приём документов → Архив договоров: POST /orders по HTTPS, порт 443."
    )
    with pytest.raises(EvidenceValidationFailure, match="explicit_call"):
        validate_response(response, context(quote))


def test_free_text_can_name_the_requirement_declared_in_the_current_source() -> None:
    question: FirstDesignQuestion = FirstDesignQuestion(
        tag="needs_input",
        question="Что означает R-03?",
        gap="Уточнить срок",
        dependent_decision="Срок жизни данных",
    )
    validate_response(FirstDesignResponse(result=question), context("R-03. Retain sales"))


def test_requested_data_crosses_bridge_without_moving_ownership_or_reversing_writes() -> None:
    response: FirstDesignResponse = FirstDesignResponse.model_validate(
        initial_answer(), strict=True
    )
    packet: DesignPacket | FirstDesignQuestion = response.result
    assert isinstance(packet, DesignPacket)
    push: Exchange = packet.exchanges[0]
    assert push.invocation
    fetch: Exchange = push.model_copy(
        update={
            "key": "fetch",
            "name": "Read stored record",
            "source": "archive",
            "target": "intake",
            "access": "read",
            "invocation": push.invocation.model_copy(
                update={"initiator": "target", "key": "get", "name": "Fetch record"}
            ),
        }
    )
    forward: Exchange = fetch.model_copy(
        update={
            "key": "return_record",
            "name": "Return record",
            "source": "intake",
            "target": "operator",
            "invocation": push.invocation.model_copy(
                update={"initiator": "target", "key": "query", "name": "Query via intake"}
            ),
        }
    )
    updated: FirstDesignResponse = FirstDesignResponse(
        result=packet.model_copy(update={"exchanges": [push, fetch, forward]})
    )
    validate_response(updated, context())
    design: FirstDesign | FirstDesignQuestion = updated.unpack()
    assert isinstance(design, FirstDesign)
    assert [(f.source, f.target, f.access, f.call) for f in design.flows] == [
        ("intake", "archive", "write", "save"),
        ("archive", "intake", "read", "get"),
        ("intake", "operator", "read", "query"),
    ]
    assert [(c.caller, c.target) for c in design.calls] == [
        ("intake", "archive"),
        ("intake", "archive"),
        ("operator", "intake"),
    ]
    assert design.datasets[0].owner == "intake"
    assert design.constraints == packet.constraints
