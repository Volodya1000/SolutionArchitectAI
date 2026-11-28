from dataclasses import replace

from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Attribute,
    Provenance,
    View,
)
from solution_architect_ai.domain.architecture.validation import Identified


def by_id[RecordT: Identified](values: tuple[RecordT, ...]) -> tuple[RecordT, ...]:
    return tuple(sorted(values, key=lambda item: str(item.id)))


def attributes(values: tuple[Attribute, ...]) -> tuple[Attribute, ...]:
    return tuple(sorted(values, key=lambda item: item.name))


def provenance(value: Provenance) -> Provenance:
    return replace(value, source_ids=tuple(sorted(value.source_ids, key=str)))


def canonical_view(view: View) -> View:
    return replace(
        view,
        nodes=by_id(tuple(replace(node, style=attributes(node.style)) for node in view.nodes)),
        edges=by_id(tuple(replace(edge, style=attributes(edge.style)) for edge in view.edges)),
        references=by_id(view.references),
        groups=by_id(
            tuple(
                replace(group, node_ids=tuple(sorted(group.node_ids, key=str)))
                for group in view.groups
            )
        ),
    )


def canonical_model(model: ArchitectureModel) -> ArchitectureModel:
    return replace(
        model,
        objects=by_id(
            tuple(
                replace(
                    item,
                    attributes=attributes(item.attributes),
                    provenance=provenance(item.provenance),
                )
                for item in model.objects
            )
        ),
        relationships=by_id(
            tuple(
                replace(
                    item,
                    attributes=attributes(item.attributes),
                    provenance=provenance(item.provenance),
                    semantics=replace(
                        item.semantics, data_ids=tuple(sorted(item.semantics.data_ids, key=str))
                    ),
                )
                for item in model.relationships
            )
        ),
        sources=by_id(model.sources),
        decisions=by_id(
            tuple(replace(item, provenance=provenance(item.provenance)) for item in model.decisions)
        ),
        folders=by_id(model.folders),
        views=by_id(tuple(canonical_view(view) for view in model.views)),
        selected_object_ids=tuple(sorted(model.selected_object_ids, key=str)),
    )
