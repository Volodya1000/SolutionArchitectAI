"""Project verified or manually reviewed settings onto the owned interface and call."""

from dataclasses import replace
from typing import Final
from uuid import UUID, uuid5

from solution_architect_ai.application.internal.architecture.data.data_attributes import (
    attribute_text,
    merged_attributes,
)
from solution_architect_ai.application.models.inbound.first_design import ConnectionDetails
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Relationship,
)
from solution_architect_ai.domain.architecture.operations import replace_record

_TRANSPORT: Final[tuple[str, ...]] = ("protocol", "port", "security")


def merged_provenance(previous: Provenance, current: Provenance) -> Provenance:
    return replace(
        current,
        source_ids=tuple(dict.fromkeys((*previous.source_ids, *current.source_ids))),
        basis=tuple(dict.fromkeys((*previous.basis, *current.basis))),
        subject_refs=tuple(dict.fromkeys((*previous.subject_refs, *current.subject_refs))),
        requirement_refs=tuple(
            dict.fromkeys((*previous.requirement_refs, *current.requirement_refs))
        ),
        rule_refs=tuple(dict.fromkeys((*previous.rule_refs, *current.rule_refs))),
        decision_refs=tuple(dict.fromkeys((*previous.decision_refs, *current.decision_refs))),
    )


def _transport_changes(
    previous: tuple[Attribute, ...], edit: ConnectionDetails
) -> dict[str, str | None]:
    values: dict[str, str | None] = {
        "protocol": edit.protocol,
        "port": str(edit.port) if edit.port is not None else None,
        "security": edit.security,
    }
    return {
        key: value
        for key, value in values.items()
        if value is not None and value != attribute_text(previous, key)
    }


def _contract(
    model: ArchitectureModel, call: Relationship, edit: ConnectionDetails
) -> ArchitectureObject | None:
    previous: ArchitectureObject | None = next(
        (o for o in model.objects if o.id == call.semantics.interface_id), None
    )
    if previous is None:
        if edit.endpoint is None:
            return None
        attributes: tuple[Attribute, ...] = tuple(
            a for a in call.attributes if a.name in _TRANSPORT
        )
        return ArchitectureObject(
            uuid5(call.id, "interface/v1"),
            edit.endpoint,
            ObjectKind.INTERFACE,
            call.provenance,
            attributes=merged_attributes(
                attributes,
                {"design_origin": "proposed_new", **_transport_changes(attributes, edit)},
            ),
            owner_id=call.target_id,
        )
    changed: dict[str, str | None] = _transport_changes(previous.attributes, edit)
    name: str = edit.endpoint or previous.name
    if not changed and name == previous.name:
        return None
    # Other calls may still use the original contract. Never change their transport.
    shared: bool = any(
        r.id != call.id and r.semantics.interface_id == previous.id for r in model.relationships
    )
    return replace(
        previous,
        id=uuid5(call.id, f"interface/v1/{previous.id}") if shared else previous.id,
        revision=1 if shared else previous.revision + 1,
        name=name,
        attributes=merged_attributes(previous.attributes, changed),
        provenance=merged_provenance(previous.provenance, call.provenance),
    )


def configure_call(
    model: ArchitectureModel, identifier: UUID, edit: ConnectionDetails
) -> tuple[ArchitectureModel, ArchitectureObject | None]:
    """Configure a newly created call revision, retaining the original for the diff."""
    call: Relationship = next(r for r in model.relationships if r.id == identifier)
    interface: ArchitectureObject | None = _contract(model, call, edit)
    settings: dict[str, str | None] = {}
    if edit.mode is not None and attribute_text(call.attributes, "mode") != edit.mode:
        settings["mode"] = edit.mode
    if interface is not None:
        model = replace(model, objects=replace_record(model.objects, interface))
        call = replace(call, semantics=replace(call.semantics, interface_id=interface.id))
        settings.update(dict.fromkeys(_TRANSPORT))
    elif call.semantics.interface_id is None:
        settings.update(_transport_changes(call.attributes, edit))
    if not settings:
        return model, None
    updated: Relationship = replace(call, attributes=merged_attributes(call.attributes, settings))
    return replace(model, relationships=replace_record(model.relationships, updated)), interface
