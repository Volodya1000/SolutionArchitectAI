from dataclasses import replace
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.check_inputs import (
    CheckInputs,
    open_risks,
    resolve_inputs,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.check_models import (
    CheckCommand,
    CheckRecord,
    DeadlineRule,
    ReadConfirmation,
)
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.services.check_service import current_inputs, record_check
from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.deadline import deadline_outcome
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


@pytest.mark.parametrize(
    ("actual", "expected"),
    [
        ("06:14", CheckOutcome.PASSED),
        ("06:15 UTC", CheckOutcome.PASSED),
        ("06:16", CheckOutcome.VIOLATION),
        (None, CheckOutcome.VIOLATION),
        ("06:00 следующего дня", CheckOutcome.NOT_RUN),
        ("05:45 Europe/Moscow", CheckOutcome.NOT_RUN),
        ("готов до продаж", CheckOutcome.NOT_RUN),
        ("06:60", CheckOutcome.NOT_RUN),
    ],
)
def test_same_day_deadline(actual: str | None, expected: CheckOutcome) -> None:
    assert (
        deadline_outcome(actual, "06:15", "UTC", AccessMode.READ, None, verified=True) == expected
    )


def test_source_and_applicability_precede_comparison() -> None:
    assert (
        deadline_outcome("06:15", "06:15", "UTC", AccessMode.READ, None, verified=False)
        == CheckOutcome.NOT_RUN
    )
    assert (
        deadline_outcome(None, "06:15", "UTC", AccessMode.READ, AccessMode.WRITE, verified=True)
        == CheckOutcome.NOT_APPLICABLE
    )
    assert (
        deadline_outcome(
            None, "06:15", "UTC", AccessMode.NOT_APPLICABLE, AccessMode.WRITE, verified=True
        )
        == CheckOutcome.NOT_RUN
    )


def sample() -> ArchitectureModel:
    origin: Provenance = Provenance("manual", "Test")
    objects: tuple[ArchitectureObject, ...] = tuple(
        ArchitectureObject(uuid4(), name, ObjectKind.COMPONENT, origin)
        for name in ("Source", "Target", "Another")
    )
    pin: SourcePin = SourcePin(uuid4(), uuid4(), uuid4(), "a" * 64, quote="By 08:10")
    req: Requirement = Requirement(
        uuid4(), 3, None, RequirementCategory.FUNCTIONAL, "Delivery", "Delivery", "accepted", (pin,)
    )
    links: tuple[Relationship, ...] = tuple(
        Relationship(
            uuid4(),
            name,
            RelationshipKind.DATA_FLOW,
            objects[0].id,
            obj.id,
            origin,
            RelationshipSemantics(access_mode=AccessMode.READ),
            (Attribute("periodicity", "06:00"),),
        )
        for name, obj in zip(("First", "Second"), objects[1:], strict=True)
    )
    return ArchitectureModel(uuid4(), "Example", objects, links, (pin,), requirements=(req,))


def reading(model: ArchitectureModel) -> ReadConfirmation:
    return ReadConfirmation(
        kind="reading",
        requirement_id=model.requirements[0].id,
        revision=3,
        source_id=model.sources[0].id,
        flow_id=model.relationships[0].id,
        scope="Day",
        reason="Read from store",
    )


def test_only_dependencies_of_reading_change_its_digest() -> None:
    model: ArchitectureModel = sample()
    binding: ReadConfirmation = reading(model)
    first: Relationship
    other: Relationship
    first, other = model.relationships
    digest: str = resolve_inputs(model, binding).digest()
    independent: ArchitectureModel = replace(
        model, relationships=(first, replace(other, name="Other flow"))
    )
    assert resolve_inputs(independent, binding).digest() == digest
    changed: ArchitectureModel = replace(
        model, relationships=(replace(first, target_id=other.target_id), other)
    )
    assert resolve_inputs(changed, binding).digest() != digest
    with pytest.raises(ArchitectureFailure, match="reading relationship"):
        resolve_inputs(
            replace(
                model,
                relationships=(
                    replace(first, semantics=RelationshipSemantics(access_mode=AccessMode.WRITE)),
                ),
            ),
            binding,
        )
    with pytest.raises(ValidationError):
        binding.model_copy(update={"reason": "  "})


def test_unrelated_and_missing_evidence_cannot_confirm() -> None:
    model: ArchitectureModel = sample()
    binding: ReadConfirmation = reading(model)
    with pytest.raises(ArchitectureFailure, match="evidence"):
        resolve_inputs(model, binding.model_copy(update={"source_id": uuid4()}))
    with pytest.raises(ArchitectureFailure, match="evidence"):
        resolve_inputs(replace(model, sources=()), binding)
    with pytest.raises(ArchitectureFailure, match="requirement and flow"):
        resolve_inputs(model, binding.model_copy(update={"revision": 4}))
    with pytest.raises(ArchitectureFailure, match="requirement and flow"):
        resolve_inputs(model, binding.model_copy(update={"flow_id": uuid4()}))
    with pytest.raises(ArchitectureFailure, match="evidence"):
        resolve_inputs(
            replace(
                model, sources=(replace(model.requirements[0].evidence[0], quote="Elsewhere"),)
            ),
            binding,
        )


@pytest.mark.parametrize(
    ("clock", "outcome"), [("08:09", CheckOutcome.PASSED), ("08:11", CheckOutcome.VIOLATION)]
)
def test_separate_task_uses_selected_limit_even_after_rename(
    clock: str, outcome: CheckOutcome
) -> None:
    task: UUID = uuid4()
    model: ArchitectureModel = sample()
    binding: ReadConfirmation = reading(model)
    rule: DeadlineRule = DeadlineRule(
        kind="deadline",
        limit="08:10",
        zone="UTC",
        requirement_id=binding.requirement_id,
        revision=3,
        source_id=binding.source_id,
        flow_id=binding.flow_id,
    )
    command: CheckCommand = CheckCommand(
        task_id=task,
        operation_id=uuid4(),
        draft=DraftDiagramSource(version=2, digest="b" * 64),
        declaration=rule,
    )
    actor: ActorContext = ActorContext.local(task)
    inputs: CheckInputs = resolve_inputs(model, rule)
    assert record_check(command, inputs, actor, verified=True).outcome == CheckOutcome.VIOLATION
    for name in ("Old", "New"):
        flow: Relationship = replace(
            inputs.flow, name=name, attributes=(Attribute("readiness", clock),)
        )
        selected: CheckInputs = resolve_inputs(replace(model, relationships=(flow,)), rule)
        assert record_check(command, selected, actor, verified=True).outcome == outcome


def test_target_without_measurement_stays_open() -> None:
    model: ArchitectureModel = sample()
    target: Requirement = replace(
        model.requirements[0],
        category=RequirementCategory.NON_FUNCTIONAL,
        original_text="N-01 · 5 seconds",
    )
    assert open_risks(replace(model, requirements=(target,))) == (
        "N-01 · 5 seconds — выполнение не подтверждено",
    )


def test_manual_record_stales_selectively_and_requires_verified_evidence() -> None:
    model: ArchitectureModel = sample()
    task: UUID = uuid4()
    actor: ActorContext = ActorContext.local(task)
    binding: ReadConfirmation = reading(model)
    inputs: CheckInputs = resolve_inputs(model, binding)
    command: CheckCommand = CheckCommand(
        task_id=task,
        operation_id=uuid4(),
        draft=DraftDiagramSource(version=1, digest="c" * 64),
        declaration=binding,
    )
    with pytest.raises(ArchitectureFailure, match="Evidence unavailable"):
        record_check(command, inputs, actor, verified=False)
    entry: CheckRecord = record_check(command, inputs, actor, verified=True)
    assert entry.outcome is None
    assert entry.actor_id == actor.id
    draft: DraftDiagramSource = DraftDiagramSource(version=2, digest="d" * 64)
    assert current_inputs(model, draft, entry) == inputs
    assert current_inputs(replace(model, sources=()), draft, entry) is None
    assert (
        current_inputs(
            replace(model, relationships=(replace(inputs.flow, revision=2),)), draft, entry
        )
        is None
    )
    assert (
        current_inputs(
            replace(model, requirements=(replace(inputs.requirement, revision=4),)), draft, entry
        )
        is None
    )
