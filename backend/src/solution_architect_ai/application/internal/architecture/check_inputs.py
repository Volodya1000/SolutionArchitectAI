from hashlib import sha256
from typing import Final
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.check_models import (
    CheckBinding,
    ReadConfirmation,
)
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.domain.architecture.model import (
    AccessMode,
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, SourcePin
from solution_architect_ai.domain.architecture.source_identity import source_pin_input_digest
from solution_architect_ai.domain.requirements import RequirementCategory

VALIDATOR: Final[str] = "draft-deadline/1"


class CheckInputs(ImmutableDTO):
    requirement: Requirement
    pin: SourcePin
    flow: Relationship
    objects: tuple[ArchitectureObject, ...]
    interaction: Relationship | None

    def digest(self) -> str:
        return sha256(self.model_dump_json().encode()).hexdigest()

    def label(self) -> str:
        names: dict[UUID, str] = {obj.id: obj.name for obj in self.objects}
        return f"{self.flow.name} · {names[self.flow.source_id]} → {names[self.flow.target_id]}"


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
    pin: SourcePin | None = next((p for p in req.evidence if p.id == binding.source_id), None)
    if pin is None or not any(
        isinstance(s, SourcePin) and source_pin_input_digest(s) == source_pin_input_digest(pin)
        for s in model.sources
    ):
        raise ArchitectureFailure("check_source_missing", "Select evidence for this requirement")
    ids: set[UUID] = {flow.source_id, flow.target_id, *flow.semantics.data_ids}
    return CheckInputs(
        requirement=req,
        pin=pin,
        flow=flow,
        objects=tuple(sorted((o for o in model.objects if o.id in ids), key=lambda o: o.id)),
        interaction=next(
            (f for f in model.relationships if f.id == flow.semantics.interaction_id), None
        ),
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
