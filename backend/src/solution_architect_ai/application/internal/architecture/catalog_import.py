from dataclasses import replace
from hashlib import sha256
from uuid import UUID, uuid5

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.catalog_models import ImportCatalog
from solution_architect_ai.domain.architecture.common import Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    TaskArchitectureScope,
    View,
    ViewFolder,
    ViewNode,
)


def catalog_candidate(
    model: ArchitectureModel, command: ImportCatalog, *, author: str, task_id: UUID
) -> ArchitectureModel:
    if model.analysis is None or (
        model.analysis.run_id != command.expected_analysis_id
        or model.analysis.cycle != command.expected_cycle
    ):
        raise ArchitectureFailure("analysis_version_conflict", "Confirm the accepted analysis")
    if model.objects or model.relationships or model.views or model.folders:
        raise ArchitectureFailure("catalog_not_empty", "The model already contains a catalogue")
    ids: tuple[UUID, ...] = tuple(item.id for item in command.catalog.objects)
    if len(set(ids)) != len(ids) or len(set(command.object_ids)) != len(command.object_ids):
        raise ArchitectureFailure("catalog_invalid", "Catalogue and view IDs must be unique")
    if not set(command.object_ids).issubset(ids):
        raise ArchitectureFailure("catalog_invalid", "The view refers to an unknown object")
    provenance: Provenance = Provenance(
        "manual", author, basis=("Uploaded architecture catalogue",)
    )
    objects: tuple[ArchitectureObject, ...] = tuple(
        ArchitectureObject(
            id=item.id,
            name=item.name,
            kind=item.kind,
            provenance=provenance,
            owner_id=item.owner_id,
            storage_id=item.storage_id,
            platform_id=item.platform_id,
            attributes=item.attributes,
        )
        for item in command.catalog.objects
    )
    folder_id: UUID = uuid5(command.operation_id, "folder")
    view_id: UUID = uuid5(command.operation_id, "view")
    return replace(
        model,
        objects=objects,
        folders=(ViewFolder(folder_id, "Логические виды"),),
        views=(
            View(
                view_id,
                command.view_name,
                folder_id,
                "logical",
                nodes=tuple(
                    ViewNode(uuid5(command.operation_id, str(object_id)), object_id)
                    for object_id in command.object_ids
                ),
            ),
        ),
        selected_object_ids=command.object_ids,
        tree_order=(folder_id, view_id),
        scope=TaskArchitectureScope(task_id, model.name, selected_object_ids=command.object_ids),
    )


def catalog_payload_digest(actor_id: UUID, command: ImportCatalog) -> str:
    return sha256(actor_id.bytes + command.model_dump_json().encode()).hexdigest()
