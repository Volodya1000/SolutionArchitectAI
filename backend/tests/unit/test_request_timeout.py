from dataclasses import replace
from typing import Final
from uuid import uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.check_inputs import (
    CheckInputs,
    resolve_inputs,
)
from solution_architect_ai.application.internal.architecture.export.report import report_page
from solution_architect_ai.application.internal.architecture.export.snapshot import ExportSnapshot
from solution_architect_ai.application.internal.architecture.proposals.data_projection import (
    model_data,
)
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    model_interactions,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.check_models import (
    CheckCommand,
    CheckJournal,
    CheckRecord,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.export_models import ExportPin
from solution_architect_ai.application.models.outbound.diagram_models import DiagramSourceIdentity
from solution_architect_ai.application.services.check_service import current_inputs, record_check
from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Provenance,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.requirements import RequirementCategory

QUOTE: Final[str] = "Сервис → Каталог: тайм-аут запроса не более 3 секунд."
DRAFT: Final[DraftDiagramSource] = DraftDiagramSource(version=4, digest="a" * 64)


def catalogue(quote: str = QUOTE) -> ArchitectureModel:
    pin: SourcePin = SourcePin(uuid4(), uuid4(), uuid4(), "b" * 64, quote=quote)
    requirement: Requirement = Requirement(
        uuid4(), 2, "N-01", RequirementCategory.NON_FUNCTIONAL, quote, quote, "accepted", (pin,)
    )
    provenance: Provenance = Provenance("manual", "Architect", source_ids=(pin.id,))
    caller: ArchitectureObject = ArchitectureObject(
        uuid4(), "Сервис", ObjectKind.COMPONENT, provenance
    )
    receiver: ArchitectureObject = ArchitectureObject(
        uuid4(), "Каталог", ObjectKind.COMPONENT, provenance
    )
    call: Relationship = Relationship(
        uuid4(),
        "Запрос расписания",
        RelationshipKind.INTERACTION,
        caller.id,
        receiver.id,
        provenance,
        attributes=(Attribute("port", 443),),
    )
    # Data returns from the catalogue, opposite to the request.
    flow: Relationship = Relationship(
        uuid4(),
        "Расписание",
        RelationshipKind.DATA_FLOW,
        receiver.id,
        caller.id,
        provenance,
        RelationshipSemantics(interaction_id=call.id, access_mode=AccessMode.READ),
        (Attribute("readiness", "07:55"),),
    )
    return ArchitectureModel(
        uuid4(), "Часы", (caller, receiver), (flow, call), (pin,), requirements=(requirement,)
    )


def command(model: ArchitectureModel, **options: object) -> CheckCommand:
    requirement: Requirement = model.requirements[0]
    return CheckCommand.model_validate(
        {
            "task_id": model.workspace_id,
            "operation_id": uuid4(),
            "draft": DRAFT,
            "declaration": {
                "kind": "timeout",
                "requirement_id": requirement.id,
                "revision": requirement.revision,
                "source_id": requirement.evidence[0].id,
                "flow_id": model.relationships[0].id,
                **options,
            },
        }
    )


def run(model: ArchitectureModel, request: CheckCommand, *, verified: bool = True) -> CheckRecord:
    inputs: CheckInputs = resolve_inputs(model, request.declaration)
    return record_check(request, inputs, ActorContext.local(request.task_id), verified=verified)


def test_a_valid_readiness_time_cannot_prove_a_request_timeout() -> None:
    model: ArchitectureModel = catalogue()
    clock: CheckCommand = command(model, kind="deadline", limit="08:00", zone="UTC")
    with pytest.raises(ArchitectureFailure, match="тайм"):
        run(model, clock)


def test_no_measurement_yields_a_plan_only_for_the_actual_call_direction() -> None:
    model: ArchitectureModel = catalogue()
    entry: CheckRecord = run(model, command(model))
    assert entry.outcome == CheckOutcome.NOT_RUN
    assert entry.actual is None
    assert entry.timeout_plan
    assert entry.timeout_plan.limit_ms == 3000
    assert entry.timeout_plan.version_id == entry.source.version_id
    assert entry.timeout_plan.quote == QUOTE
    assert entry.timeout_plan.flow_id == model.relationships[0].id
    assert entry.timeout_plan.interaction_id == model.relationships[1].id
    assert entry.timeout_plan.caller == "Сервис"
    assert entry.timeout_plan.receiver == "Каталог"
    assert entry.timeout_plan.dependency_digest == entry.dependency_digest
    assert CheckRecord.model_validate_json(entry.model_dump_json()) == entry


@pytest.mark.parametrize(
    "quote",
    [
        "Каталог → Сервис: тайм-аут запроса 3 секунды.",
        "Сервис → Каталог: срок готовности 03:00.",
        "Сервис → Каталог: тайм-аут запроса от 3 до 5 секунд.",
        "Сервис → Каталог: тайм-аут запроса не менее 3 секунд.",
        "Сервис → Каталог: тайм-аут запроса 3 секунды, кроме выходных.",
        "Сервис → Каталог: тайм-аут запроса 0 секунд.",
        "Сервис → Каталог: тайм-аут запроса -3 секунды.",
    ],
)
def test_another_call_or_an_ambiguous_quote_cannot_authorize_a_test(quote: str) -> None:
    model: ArchitectureModel = catalogue(quote)
    with pytest.raises(ArchitectureFailure, match="цитат"):
        run(model, command(model))


@pytest.mark.parametrize(
    ("quote", "limit"),
    [
        ("Таймаут запроса к каталогу — 5 секунд.", 5000),
        ("Таймаут запроса к каталогу — 3 секунды.", 3000),
        ("N-01. Сервис -> Каталог: тайм-аут не более 500 мс.", 500),
        ("Сервис → Каталог: таймаут 2,5 секунды", 2500),
    ],
)
def test_unambiguous_pinned_timeout_units(quote: str, limit: int) -> None:
    model: ArchitectureModel = catalogue(quote)
    result: CheckRecord = run(model, command(model))
    assert result.timeout_plan
    assert result.timeout_plan.limit_ms == limit


def measurement(plan: CheckRecord) -> dict[str, object]:
    assert plan.timeout_plan
    return {
        "plan": plan.timeout_plan.model_dump(mode="json"),
        "run_id": str(uuid4()),
        "measured_at": "2026-01-03T15:10:02Z",
        "clock": "monotonic",
        "environment": "integration",
        "method": "GET",
        "timeout_ms": 3000,
        "elapsed_us": 3_000_000,
        "result": {"kind": "response", "status_code": 200},
    }


def measured(model: ArchitectureModel, sample: dict[str, object]) -> CheckRecord:
    request: CheckCommand = command(model, measurement=sample)
    return run(model, request.model_copy(update={"operation_id": sample["run_id"]}))


@pytest.mark.parametrize(
    ("elapsed", "result", "outcome"),
    [
        (2_999_999, {"kind": "response", "status_code": 200}, CheckOutcome.PASSED),
        (3_000_000, {"kind": "response", "status_code": 204}, CheckOutcome.PASSED),
        (3_000_001, {"kind": "response", "status_code": 200}, CheckOutcome.VIOLATION),
        (3_001_000, {"kind": "timeout"}, CheckOutcome.VIOLATION),
        (1450, {"kind": "timeout"}, CheckOutcome.NOT_RUN),
        (100, {"kind": "network_error"}, CheckOutcome.NOT_RUN),
        (200, {"kind": "response", "status_code": 503}, CheckOutcome.NOT_RUN),
    ],
)
def test_only_a_completed_successful_response_within_the_inclusive_limit_passes(
    elapsed: int, result: dict[str, object], outcome: CheckOutcome
) -> None:
    model: ArchitectureModel = catalogue()
    plan: CheckRecord = run(model, command(model))
    report: CheckRecord = measured(
        model, measurement(plan) | {"elapsed_us": elapsed, "result": result}
    )
    assert report.outcome == outcome
    assert report.actual is None
    assert report.timeout_plan == plan.timeout_plan
    assert CheckRecord.model_validate_json(report.model_dump_json()) == report


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("elapsed_us", None),
        ("elapsed_us", -1),
        ("elapsed_us", "3000000"),
        ("elapsed_us", True),
        ("measured_at", "2026-01-03T15:10:02"),
        ("clock", "wall-clock"),
        ("result", {"kind": "passed"}),
        ("result", {"kind": "response"}),
        ("result", {"kind": "timeout", "status_code": 200}),
        ("timeout_ms", 5000),
        ("environment", "loopback"),
        ("url", "https://invalid.invalid"),
        ("passed", True),
    ],
)
def test_malformed_or_self_certified_measurements_have_no_outcome(
    field: str, value: object
) -> None:
    model: ArchitectureModel = catalogue()
    sample: dict[str, object] = measurement(run(model, command(model)))
    with pytest.raises(ValidationError, match="measurement"):
        measured(model, sample | {field: value})


def test_changed_document_or_contract_invalidates_the_measurement_and_prevents_reuse() -> None:
    model: ArchitectureModel = catalogue()
    plan: CheckRecord = run(model, command(model))
    sample: dict[str, object] = measurement(plan)
    report: CheckRecord = measured(model, sample)
    flow: Relationship
    call: Relationship
    flow, call = model.relationships
    current: DraftDiagramSource = DraftDiagramSource(version=5, digest="f" * 64)
    assert current_inputs(replace(model, name="Other title"), current, report) is not None
    pin: SourcePin = replace(plan.source, version_id=uuid4())
    requirement: Requirement = replace(model.requirements[0], evidence=(pin,))
    changed: ArchitectureModel
    for changed in (
        replace(model, sources=(pin,), requirements=(requirement,)),
        replace(model, relationships=(flow, replace(call, attributes=(Attribute("port", 8443),)))),
        replace(model, relationships=(replace(flow, revision=flow.revision + 1), call)),
    ):
        assert current_inputs(changed, current, report) is None
        with pytest.raises(ArchitectureFailure, match="измен"):
            measured(changed, sample)
    assert report.outcome == CheckOutcome.PASSED


def test_unverified_or_unlinked_claims_never_get_a_plan() -> None:
    model: ArchitectureModel = catalogue()
    with pytest.raises(ArchitectureFailure, match="источник"):
        run(model, command(model), verified=False)
    flow: Relationship = model.relationships[0]
    unlinked: ArchitectureModel = replace(
        model, relationships=(replace(flow, semantics=RelationshipSemantics()),)
    )
    with pytest.raises(ArchitectureFailure, match="вызов"):
        run(unlinked, command(unlinked))


def test_export_distinguishes_a_loopback_sample_from_the_original_unmeasured_plan() -> None:
    model: ArchitectureModel = catalogue()
    plan: CheckRecord = run(model, command(model))
    report: CheckRecord = measured(
        model,
        measurement(plan)
        | {"environment": "loopback", "simulated_delay_ms": 100, "elapsed_us": 100_123},
    )
    journal: CheckJournal = CheckJournal(
        version=DRAFT.version,
        draft=DRAFT,
        issues=(),
        history=(report, plan),
        current_ids=(report.command.operation_id, plan.command.operation_id),
        risks=(),
    )
    snapshot: ExportSnapshot = ExportSnapshot(
        ExportPin(task_id=model.workspace_id, draft=DRAFT, journal_digest="c" * 64),
        DiagramSourceIdentity(model.workspace_id, DRAFT, model.name, DRAFT.digest),
        model,
        b"{}",
        journal,
        model_data(model, DRAFT, model.workspace_id, DRAFT.digest, model.name),
        model_interactions(model, DRAFT, model.workspace_id, DRAFT.digest, model.name),
    )
    page: str = report_page(snapshot).decode()
    assert "Сервис → Каталог" in page
    assert "Каталог → Сервис" in page
    assert "3000 мс" in page
    assert "100.123 мс" in page
    assert "Учебный замер" in page
    assert "Замер отсутствует" in page
    assert str(report.source.version_id) in page
    assert "07:55" not in page


def test_a_short_source_fragment_does_not_turn_a_timeout_requirement_into_a_clock_deadline() -> (
    None
):
    model: ArchitectureModel = catalogue("3 секунды")
    requirement: Requirement = replace(model.requirements[0], original_text=QUOTE)
    model = replace(model, requirements=(requirement,))
    with pytest.raises(ArchitectureFailure, match="тайм"):
        run(model, command(model, kind="deadline", limit="08:00", zone="UTC"))


def test_an_ambiguous_caller_cannot_be_inferred_from_a_shared_pin() -> None:
    model: ArchitectureModel = catalogue("Таймаут запроса к каталогу — 3 секунды.")
    other: Relationship = replace(model.relationships[1], id=uuid4(), name="Второй вызов")
    ambiguous: ArchitectureModel = replace(model, relationships=(*model.relationships, other))
    with pytest.raises(ArchitectureFailure, match="цитат"):
        run(ambiguous, command(ambiguous))


def test_an_interface_only_edit_stales_the_sample() -> None:
    model: ArchitectureModel = catalogue()
    api: ArchitectureObject = ArchitectureObject(
        uuid4(),
        "Catalogue API",
        ObjectKind.INTERFACE,
        model.objects[1].provenance,
        attributes=(Attribute("port", 443),),
    )
    call: Relationship = replace(
        model.relationships[1], semantics=RelationshipSemantics(interface_id=api.id)
    )
    before: ArchitectureModel = replace(
        model, objects=(*model.objects, api), relationships=(model.relationships[0], call)
    )
    saved: CheckRecord = measured(before, measurement(run(before, command(before))))
    updated: ArchitectureObject = replace(api, attributes=(Attribute("port", 8443),))
    after: ArchitectureModel = replace(before, objects=(*model.objects, updated))
    assert current_inputs(before, DRAFT, saved)
    assert current_inputs(after, DRAFT, saved) is None


def test_the_clock_and_measurement_cannot_be_replaced_by_an_author_assertion() -> None:
    model: ArchitectureModel = catalogue()
    plan: CheckRecord = run(model, command(model))
    sample: dict[str, object] = measurement(plan)
    with pytest.raises(ArchitectureFailure, match="дату"):
        measured(model, sample | {"measured_at": "2999-02-02T06:10:00Z"})
    with pytest.raises(ArchitectureFailure, match="идентификатор"):
        run(model, command(model, measurement=sample))
    with pytest.raises(ValidationError, match="measured_at"):
        measured(model, sample | {"measured_at": 0})


def test_a_loopback_response_cannot_precede_its_own_delay() -> None:
    model: ArchitectureModel = catalogue()
    sample: dict[str, object] = measurement(run(model, command(model)))
    with pytest.raises(ValidationError, match="measurement"):
        measured(model, sample | {"environment": "loopback", "simulated_delay_ms": 4000})


def test_existing_clock_records_keep_their_serialized_fields_and_digest() -> None:
    model: ArchitectureModel = catalogue("Подготовить отчёт до 08:00 UTC.")
    clock: CheckCommand = command(model, kind="deadline", limit="08:00", zone="UTC")
    entry: CheckRecord = run(model, clock)
    assert entry.outcome == CheckOutcome.PASSED
    assert "timeout_plan" not in entry.model_dump()
    inputs: CheckInputs = resolve_inputs(model, clock.declaration)
    assert "timeout_ms" not in inputs.model_dump()
    assert CheckRecord.model_validate_json(entry.model_dump_json()) == entry
    assert current_inputs(model, DRAFT, entry) == inputs


def test_a_shared_route_requires_an_unambiguous_binding_to_the_specific_call() -> None:
    model: ArchitectureModel = catalogue()
    original: CheckRecord = measured(model, measurement(run(model, command(model))))
    other: Relationship = replace(
        model.relationships[1],
        id=uuid4(),
        name="Второй вызов",
        attributes=(Attribute("port", 8443),),
    )
    ambiguous: ArchitectureModel = replace(model, relationships=(*model.relationships, other))
    assert current_inputs(ambiguous, DRAFT, original) is None
    with pytest.raises(ArchitectureFailure, match="цитат"):
        run(ambiguous, command(ambiguous))
    unpinned: Relationship = replace(other, provenance=Provenance("manual", "Architect"))
    resolved: ArchitectureModel = replace(model, relationships=(*model.relationships, unpinned))
    assert current_inputs(resolved, DRAFT, original)
    wrong: ArchitectureModel = replace(
        model,
        relationships=(
            model.relationships[0],
            replace(model.relationships[1], provenance=unpinned.provenance),
            other,
        ),
    )
    with pytest.raises(ArchitectureFailure, match="цитат"):
        run(wrong, command(wrong))


@pytest.mark.parametrize(
    ("name", "quote"),
    [
        ("A" * 513, "Таймаут запроса к каталогу — 3 секунды."),
        ("Сервис", QUOTE + " " * 4096),
    ],
)
def test_an_oversize_source_cannot_leak_a_validation_error(name: str, quote: str) -> None:
    model: ArchitectureModel = catalogue(quote)
    caller: ArchitectureObject = replace(model.objects[0], name=name)
    changed: ArchitectureModel = replace(model, objects=(caller, model.objects[1]))
    with pytest.raises(ArchitectureFailure, match="цитат"):
        run(changed, command(changed))
