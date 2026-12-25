from hashlib import sha256
from typing import Final
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.check_models import (
    CheckBinding,
    ReadConfirmation,
    TimeoutRule,
)
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.application.models.inbound.timeout_measurement import (
    MAX_PLAN_NAME_LENGTH,
    MAX_PLAN_QUOTE_LENGTH,
)
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.request_timeout import request_limit_ms
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.architecture.source_identity import source_pin_input_digest
from solution_architect_ai.domain.requirements import RequirementCategory

VALIDATOR: Final[str] = "draft-deadline/1"
TIMEOUT_VALIDATOR: Final[str] = "request-timeout/1"


class CheckInputs(ImmutableDTO):
    requirement: Requirement
    pin: SourcePin
    flow: Relationship
    objects: tuple[ArchitectureObject, ...]
    interaction: Relationship | None
    timeout_ms: int | None = Field(default=None, exclude_if=lambda value: value is None)

    def digest(self) -> str:
        return sha256(self.model_dump_json().encode()).hexdigest()

    def label(self) -> str:
        names: dict[UUID, str] = {obj.id: obj.name for obj in self.objects}
        return f"{self.flow.name} · {names[self.flow.source_id]} → {names[self.flow.target_id]}"


def _single_binding(model: ArchitectureModel, call: Relationship, pin: SourcePin) -> bool:
    names: dict[UUID, str] = {
        obj.id: " ".join(obj.name.casefold().split()) for obj in model.objects
    }
    route: tuple[str, str] = names[call.source_id], names[call.target_id]
    matching: set[UUID] = set()
    pinned: set[UUID] = set()
    for candidate in model.relationships:
        if candidate.kind != RelationshipKind.INTERACTION:
            continue
        if pin.id in candidate.provenance.source_ids:
            pinned.add(candidate.id)
        if (names[candidate.source_id], names[candidate.target_id]) == route:
            matching.add(candidate.id)
    if len(matching) > 1 and matching & pinned != {call.id}:
        raise ArchitectureFailure(
            "check_timeout_ambiguous",
            "Между участниками несколько вызовов. Выберите цитату для одного из них.",
        )
    return pinned == {call.id}


def bound_timeout(
    model: ArchitectureModel, flow: Relationship, call: Relationship | None, pin: SourcePin
) -> int:
    if (
        call is None
        or call.kind != RelationshipKind.INTERACTION
        or call.source_id == call.target_id
        or {flow.source_id, flow.target_id} != {call.source_id, call.target_id}
    ):
        raise ArchitectureFailure(
            "check_call_missing", "Для этого потока нужен вызов между теми же участниками."
        )
    names: dict[UUID, str] = {obj.id: obj.name for obj in model.objects}
    if (
        len(pin.quote or "") > MAX_PLAN_QUOTE_LENGTH
        or max(len(names[call.source_id]), len(names[call.target_id])) > MAX_PLAN_NAME_LENGTH
    ):
        raise ArchitectureFailure(
            "check_timeout_too_long", "Слишком длинная цитата или имя участника вызова."
        )
    limit: int | None = request_limit_ms(
        pin.quote or "",
        names[call.source_id],
        names[call.target_id],
        single_binding=_single_binding(model, call, pin),
    )
    if limit is None:
        raise ArchitectureFailure(
            "check_timeout_ambiguous",
            "Выберите цитату, явно задающую один тайм-аут для этого вызова (секунды или миллисекунды).",
        )
    return limit


def _source(model: ArchitectureModel, req: Requirement, source_id: UUID) -> SourcePin:
    pin: SourcePin | None = next((p for p in req.evidence if p.id == source_id), None)
    if pin is None or not any(
        isinstance(s, SourcePin) and source_pin_input_digest(s) == source_pin_input_digest(pin)
        for s in model.sources
    ):
        raise ArchitectureFailure("check_source_missing", "Select evidence for this requirement")
    return pin


def resolve_inputs(model: ArchitectureModel, binding: CheckBinding) -> CheckInputs:
    req: Requirement | None = next(
        (
            r
            for r in model.requirements
            if r.id == binding.requirement_id and r.revision == binding.revision
        ),
        None,
    )
    flow: Relationship | None = next(
        (
            f
            for f in model.relationships
            if f.id == binding.flow_id and f.kind == RelationshipKind.DATA_FLOW
        ),
        None,
    )
    if req is None or flow is None:
        raise ArchitectureFailure("check_subject_missing", "Select a current requirement and flow")
    if isinstance(binding, ReadConfirmation) and flow.semantics.access_mode not in {
        AccessMode.READ,
        AccessMode.READ_WRITE,
    }:
        raise ArchitectureFailure("check_read_required", "Select a reading relationship")
    pin: SourcePin = _source(model, req, binding.source_id)
    ids: set[UUID] = {flow.source_id, flow.target_id, *flow.semantics.data_ids}
    interaction: Relationship | None = next(
        (f for f in model.relationships if f.id == flow.semantics.interaction_id), None
    )
    timeout_ms: int | None = None
    if isinstance(binding, TimeoutRule):
        timeout_ms = bound_timeout(model, flow, interaction, pin)
        ids.update(
            link.semantics.interface_id
            for link in (flow, interaction)
            if link is not None and link.semantics.interface_id is not None
        )
    return CheckInputs(
        requirement=req,
        pin=pin,
        flow=flow,
        objects=tuple(sorted((o for o in model.objects if o.id in ids), key=lambda o: o.id)),
        interaction=interaction,
        timeout_ms=timeout_ms,
    )


def open_risks(model: ArchitectureModel) -> tuple[str, ...]:
    targets: list[str] = [
        f"{r.original_text} — выполнение не подтверждено"
        for r in model.requirements
        if r.category == RequirementCategory.NON_FUNCTIONAL
    ]
    if model.analysis:
        targets.extend(r.consequences for r in model.analysis.risks if r.status == "open")
    return tuple(sorted(targets))
