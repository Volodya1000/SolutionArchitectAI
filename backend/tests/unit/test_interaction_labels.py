from dataclasses import replace
from uuid import UUID, uuid4

from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    Attribute,
    ObjectKind,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
)
from solution_architect_ai.infrastructure.rendering.plantuml_projection import interaction_label


def test_call_label_reflects_interface_transport_while_retaining_local_name_and_data_direction() -> (
    None
):
    source: UUID = uuid4()
    target: UUID = uuid4()
    provenance: Provenance = Provenance("manual", "architect")
    interface: ArchitectureObject = ArchitectureObject(
        uuid4(),
        "Directory API",
        ObjectKind.INTERFACE,
        provenance,
        owner_id=target,
        attributes=(
            Attribute("protocol", "HTTPS"),
            Attribute("port", "443"),
            Attribute("security", "TLS"),
        ),
    )
    call: Relationship = Relationship(
        uuid4(),
        "Get directory",
        RelationshipKind.INTERACTION,
        source,
        target,
        provenance,
        RelationshipSemantics(interface_id=interface.id),
    )
    assert (
        interaction_label("Fetch source", call, {interface.id: interface})
        == "Fetch source · Directory API · HTTPS/443 · TLS"
    )
    changed: ArchitectureObject = replace(
        interface,
        attributes=(
            Attribute("protocol", "HTTPS"),
            Attribute("port", "8443"),
            Attribute("security", "mTLS"),
        ),
    )
    assert (
        interaction_label(call.name, call, {changed.id: changed})
        == "Get directory · Directory API · HTTPS/8443 · mTLS"
    )
    flow: Relationship = replace(
        call, kind=RelationshipKind.DATA_FLOW, source_id=target, target_id=source
    )
    assert (
        interaction_label("Reference response", flow, {changed.id: changed}) == "Reference response"
    )
    assert (call.source_id, call.target_id, flow.source_id, flow.target_id) == (
        source,
        target,
        target,
        source,
    )
