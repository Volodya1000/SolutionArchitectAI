from dataclasses import dataclass
from uuid import UUID

from pydantic import JsonValue

from solution_architect_ai.application.errors.proposal_errors import ProposalBaseChanged
from solution_architect_ai.application.internal.architecture.initial.context import (
    FirstDesignContext,
    first_context,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
    canonical_json,
)
from solution_architect_ai.application.models.inbound.first_design import StartDialogue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ObjectKind,
    Relationship,
    RelationshipKind,
    View,
)


@dataclass(frozen=True)
class DialogueContext(FirstDesignContext):
    command: StartDialogue
    keys: dict[UUID, str]


def call_refs(context: DialogueContext, r: Relationship) -> tuple[str, ...]:
    return tuple(
        alias
        for alias, g in context.grounds.items()
        if alias.startswith("R") and set(g.requirements).intersection(r.provenance.requirement_refs)
    )


def subject_keys(model: ArchitectureModel) -> dict[UUID, str]:
    return {
        **{
            o.id: f"{'d' if o.kind == ObjectKind.DATA else 'o'}{i}"
            for i, o in enumerate(model.objects, 1)
        },
        **{
            r.id: f"{'c' if r.kind == RelationshipKind.INTERACTION else 'f'}{i}"
            for i, r in enumerate(model.relationships, 1)
            if r.kind in {RelationshipKind.DATA_FLOW, RelationshipKind.INTERACTION}
        },
    }


def selected_view(model: ArchitectureModel, command: StartDialogue) -> View:
    view: View | None = next((v for v in model.views if v.id == command.view_id), None)
    if not view:
        raise ProposalBaseChanged()
    kind: RelationshipKind = (
        RelationshipKind.INTERACTION
        if command.projection == "interactions"
        else RelationshipKind.DATA_FLOW
    )
    edges: set[UUID] = {e.relationship_id for e in view.edges}
    visible: set[UUID] = set()
    for link in model.relationships:
        if link.id in edges and link.kind == kind:
            visible.update((link.id, link.source_id, link.target_id, *link.semantics.data_ids))
    if not visible or view.groups:
        visible.update(n.object_id for n in view.nodes)
    if command.subject_id not in visible:
        raise ProposalBaseChanged()
    return view


def connection_manifest(model: ArchitectureModel, command: StartDialogue) -> dict[str, JsonValue]:
    if command.connection_edit is None:
        return {}
    if not any(
        link.kind == RelationshipKind.INTERACTION and link.id == command.subject_id
        for link in model.relationships
    ):
        raise ProposalBaseChanged()
    return {"connection_edit": command.connection_edit.model_dump(mode="json")}


def dialogue_context(
    model: ArchitectureModel, command: StartDialogue, feedback: str | None
) -> DialogueContext:
    view: View = selected_view(model, command)
    context: FirstDesignContext = first_context(model)
    keys: dict[UUID, str] = subject_keys(model)
    manifest: JsonValue = JSON_ADAPTER.validate_json(context.manifest_json)
    if not isinstance(manifest, dict):
        raise ValueError("Expected a design manifest")
    manifest.update(connection_manifest(model, command))
    manifest.update(
        {
            "contract": "architecture-dialogue/v3",
            "view": view.name,
            "projection": command.projection,
            "subject": keys[command.subject_id],
            "intent": command.intent,
            "request": command.request_text,
            "previous": feedback,
            "objects": {
                keys[o.id]: {
                    "kind": o.kind.value,
                    "name": o.name,
                    "owner": keys[o.owner_id] if o.owner_id else None,
                    "storage": keys[o.storage_id] if o.storage_id else None,
                    "attributes": {
                        a.name: JSON_ADAPTER.validate_python(
                            list(a.value) if isinstance(a.value, tuple) else a.value
                        )
                        for a in o.attributes
                    },
                }
                for o in model.objects
            },
            "links": {
                keys[r.id]: {
                    "kind": r.kind.value,
                    "name": r.name,
                    "source": keys[r.source_id],
                    "target": keys[r.target_id],
                    "data": [keys[k] for k in r.semantics.data_ids],
                    "access": r.semantics.access_mode.value,
                    "call": keys.get(r.semantics.interaction_id)
                    if r.semantics.interaction_id
                    else None,
                    "attributes": {
                        a.name: JSON_ADAPTER.validate_python(
                            list(a.value) if isinstance(a.value, tuple) else a.value
                        )
                        for a in r.attributes
                    },
                }
                for r in model.relationships
                if r.id in keys
            },
            "design_decisions": [d.proposal for d in model.decisions],
        }
    )
    return DialogueContext(
        model, canonical_json(manifest), context.grounds, context.coverage, command, keys
    )
