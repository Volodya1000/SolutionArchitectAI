import json
from dataclasses import replace
from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from backend.test_helpers.architecture_pin_boundaries import pinned_boundary_model
from solution_architect_ai.application.errors.proposal_errors import (
    ProposalBaseChanged,
    ProposalFailure,
)
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.initial.validation import (
    selected_design,
    validate_design,
    validate_response,
)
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
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesign,
    FirstSelection,
    ItemEdit,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisAnswer, AnalysisQuestion
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from tools.fake_llm.initial import initial_answer


def context() -> FirstDesignContext:
    model: ArchitectureModel = pinned_boundary_model(uuid4())
    assert model.analysis
    active: Requirement = model.requirements[0]
    pin: SourcePin = replace(active.evidence[0], quote="Retain sales")
    old: Requirement = replace(
        active,
        id=uuid4(),
        normalized_text="Expired analysis",
        evidence=(replace(pin, id=uuid4(), quote="Expired BRD"),),
    )
    return first_context(
        replace(
            model,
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
