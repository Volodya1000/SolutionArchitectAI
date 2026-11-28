from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.protocols.architecture_protocols import DecodedModel
from solution_architect_ai.domain.architecture.commands import (
    MoveViewNode,
    PutFolder,
    PutObject,
    PutRelationship,
    PutView,
    RemoveObject,
    RemoveView,
    RenameObject,
    SetRelationshipTarget,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    Approval,
    ApprovalStatus,
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
    Provenance,
    Quality,
    QualityStatus,
    Relationship,
    RelationshipSemantics,
    View,
    ViewEdge,
    ViewFolder,
    ViewReference,
)
from solution_architect_ai.domain.architecture.operations import (
    ArchitectureCommandError,
    ProjectedNode,
    apply_command,
    object_usages,
    project_view,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.persistence.architecture.codec import decode_model, encode_model

FIXTURE: Final[Path] = Path(__file__).parents[1] / "fixtures/pr4a/reporting-draft.json"


def reporting_model() -> ArchitectureModel:
    model: ArchitectureModel | None = decode_model(FIXTURE.read_text(encoding="utf-8")).model
    assert model is not None
    return model


def test_reporting_round_trip_and_shared_identity_with_local_layout() -> None:
    model: ArchitectureModel = reporting_model()
    assert validate_model(model).valid
    assert len(model.objects) == 31
    assert len(model.relationships) == 26
    shared_id: UUID = next(
        item.id for item in model.objects if item.name == "Система корпоративного доступа"
    )
    first_id: UUID = model.views[0].id
    first_node_id: UUID = next(
        node.id for node in model.views[0].nodes if node.object_id == shared_id
    )
    changed: ArchitectureModel = apply_command(
        model, RenameObject(shared_id, "Корпоративный доступ")
    )
    changed = apply_command(changed, MoveViewNode(first_id, first_node_id, 123.0, 456.0))
    restored: ArchitectureModel | None = decode_model(encode_model(changed)).model
    assert restored == changed
    assert encode_model(restored) == encode_model(changed)
    assert '"schema_version": "1.0"' in encode_model(changed)
    assert restored.folders == model.folders
    assert restored.relationships == model.relationships
    assert restored.objects == changed.objects
    assert restored.views[1] == model.views[1]
    view: View
    for view in restored.views:
        assert (
            next(
                node for node in project_view(restored, view.id) if node.object_id == shared_id
            ).name
            == "Корпоративный доступ"
        )
    assert next(node for node in restored.views[0].nodes if node.id == first_node_id).x == 123
    assert (
        next(item for item in restored.objects if item.id == shared_id).provenance
        == next(item for item in model.objects if item.id == shared_id).provenance
    )


def test_dangling_relationship_reports_identity_field_reason_and_can_be_repaired() -> None:
    model: ArchitectureModel = reporting_model()
    relation_id: UUID = model.relationships[0].id
    broken: ArchitectureModel = replace(
        model,
        relationships=(
            replace(model.relationships[0], target_id=uuid4()),
            *model.relationships[1:],
        ),
    )
    restored: ArchitectureModel | None = decode_model(encode_model(broken)).model
    assert restored is not None
    issue: ValidationIssue = next(
        issue for issue in validate_model(restored).issues if issue.entity_id == relation_id
    )
    assert issue.field == "target_id"
    assert issue.code == "missing_reference"
    assert issue.message


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("{", "invalid_json"),
        ('{"schema_version":"1.0","schema_version":"1.0"}', "duplicate_key"),
        ('{"schema_version":"99"}', "unsupported_version"),
        ('{"schema_version":"1.0"}', "invalid_shape"),
    ],
)
def test_invalid_serialized_input(raw: str, code: str) -> None:
    result: DecodedModel = decode_model(raw)
    assert result.model is None
    assert result.validation.issues[0].code == code


def test_duplicates_missing_names_tree_cycles_and_include_integrity() -> None:
    model: ArchitectureModel = reporting_model()
    duplicate: ArchitectureModel = replace(model, objects=(*model.objects, model.objects[0]))
    assert any(issue.code == "duplicate_id" for issue in validate_model(duplicate).issues)
    empty: ArchitectureModel = replace(
        model, objects=(replace(model.objects[0], name=""), *model.objects[1:])
    )
    assert any(issue.field == "name" for issue in validate_model(empty).issues)
    cyclic: ArchitectureModel = replace(
        model,
        folders=tuple(
            replace(folder, parent_id=model.folders[0].id) if folder.parent_id is None else folder
            for folder in model.folders
        ),
    )
    assert any(issue.code == "folder_cycle" for issue in validate_model(cyclic).issues)
    included: ArchitectureModel = replace(
        model,
        views=(
            replace(model.views[0], references=(ViewReference(uuid4(), uuid4()),)),
            *model.views[1:],
        ),
    )
    assert any(issue.field == "target_view_id" for issue in validate_model(included).issues)
    self_include: ArchitectureModel = replace(
        model,
        views=(
            replace(model.views[0], references=(ViewReference(uuid4(), model.views[0].id),)),
            *model.views[1:],
        ),
    )
    assert any(issue.code == "self_include" for issue in validate_model(self_include).issues)


def test_canonical_json_sorts_sets_but_preserves_tree_and_line_order() -> None:
    model: ArchitectureModel = reporting_model()
    reordered: ArchitectureModel = replace(
        model,
        objects=tuple(
            replace(
                item,
                provenance=replace(
                    item.provenance, source_ids=tuple(reversed(item.provenance.source_ids))
                ),
                attributes=tuple(reversed(item.attributes)),
            )
            for item in reversed(model.objects)
        ),
        relationships=tuple(
            replace(
                item,
                semantics=replace(
                    item.semantics, data_ids=tuple(reversed(item.semantics.data_ids))
                ),
            )
            for item in reversed(model.relationships)
        ),
    )
    assert encode_model(reordered) == encode_model(model)
    assert encode_model(
        replace(model, tree_order=tuple(reversed(model.tree_order)))
    ) != encode_model(model)


def test_domain_edits_preserve_provenance_and_invalidate_quality_and_approval() -> None:
    model: ArchitectureModel = reporting_model()
    value: ArchitectureObject = replace(
        model.objects[0],
        quality=Quality(QualityStatus.CONFIRMED, "Earlier check"),
        approval=Approval(ApprovalStatus.APPROVED, "Earlier approval"),
    )
    original: ArchitectureModel = replace(model, objects=(value, *model.objects[1:]))
    edited: ArchitectureModel = apply_command(
        original,
        PutObject(replace(value, name="Изменено", provenance=Provenance("forged", "other"))),
    )
    assert edited.objects[0].provenance == value.provenance
    assert edited.objects[0].quality.status == QualityStatus.NEEDS_REVIEW
    assert edited.objects[0].approval.status == ApprovalStatus.NOT_REQUESTED
    renamed: ArchitectureModel = apply_command(original, RenameObject(value.id, "Переименовано"))
    assert renamed.objects[0].approval.status == ApprovalStatus.NOT_REQUESTED


def test_local_label_override_and_include_survive_rename_and_move() -> None:
    model: ArchitectureModel = reporting_model()
    first: View = model.views[0]
    target: UUID = model.views[1].id
    local_view: View = replace(
        first,
        nodes=(replace(first.nodes[0], label_override="Моя подпись"), *first.nodes[1:]),
        references=(ViewReference(uuid4(), target),),
    )
    edited: ArchitectureModel = apply_command(model, PutView(local_view))
    assert validate_model(edited).valid
    edited = apply_command(edited, RenameObject(first.nodes[0].object_id, "Общее имя"))
    projected: ProjectedNode = project_view(edited, first.id)[0]
    assert projected.name == "Общее имя"
    assert projected.label == "Моя подпись"
    assert projected.has_label_override
    with pytest.raises(ArchitectureCommandError, match="included"):
        apply_command(edited, RemoveView(target))
    renamed_target: View = replace(model.views[1], name="Новое имя", folder_id=model.folders[0].id)
    edited = apply_command(edited, PutView(renamed_target))
    assert validate_model(edited).valid
    assert edited.views[0].references[0].target_view_id == target


def test_deletion_reports_usages_and_removing_display_keeps_catalogue() -> None:
    model: ArchitectureModel = reporting_model()
    used_id: UUID = model.views[0].nodes[0].object_id
    assert model.views[0].id in object_usages(model, used_id)
    with pytest.raises(ArchitectureCommandError, match="used by"):
        apply_command(model, RemoveObject(used_id))
    edited: ArchitectureModel = apply_command(model, RemoveView(model.views[0].id))
    assert edited.objects == model.objects
    assert validate_model(edited).valid
    unused: ArchitectureObject = ArchitectureObject(
        uuid4(), "Новый компонент", ObjectKind.COMPONENT, Provenance("manual", "Architect")
    )
    edited = apply_command(edited, PutObject(unused))
    edited = apply_command(edited, RemoveObject(unused.id))
    assert edited.objects == model.objects
    with pytest.raises(ArchitectureCommandError):
        apply_command(edited, RenameObject(uuid4(), "missing"))


def test_endpoint_types_visual_edges_and_source_references_are_checked() -> None:
    model: ArchitectureModel = reporting_model()
    relation: Relationship = model.relationships[0]
    broken: ArchitectureModel = apply_command(
        model,
        PutRelationship(
            replace(
                relation,
                semantics=RelationshipSemantics(
                    data_ids=(model.objects[0].id,),
                    interface_id=model.objects[0].id,
                    interaction_id=uuid4(),
                ),
            )
        ),
    )
    assert any(issue.code == "invalid_endpoint_type" for issue in validate_model(broken).issues)
    missing_source: ArchitectureModel = replace(model, sources=())
    assert any(
        issue.field == "provenance.source_ids" for issue in validate_model(missing_source).issues
    )
    first: View = model.views[0]
    mismatched: ViewEdge = replace(first.edges[0], source_node_id=first.edges[0].target_node_id)
    broken = apply_command(model, PutView(replace(first, edges=(mismatched, *first.edges[1:]))))
    assert any(issue.code == "endpoint_mismatch" for issue in validate_model(broken).issues)
    repaired: ArchitectureModel = apply_command(
        model, SetRelationshipTarget(relation.id, relation.target_id)
    )
    assert validate_model(repaired).valid
    moved_folder: ArchitectureModel = apply_command(
        model, PutFolder(replace(model.folders[0], name="Каталог"))
    )
    assert validate_model(moved_folder).valid


def test_large_integer_attribute_is_lossless() -> None:
    model: ArchitectureModel = reporting_model()
    raw: str = encode_model(model).replace('"value": 443', '"value": 9007199254740993', 1)
    restored: DecodedModel = decode_model(raw)
    assert restored.model is not None
    assert "9007199254740993" in encode_model(restored.model)


def test_inserted_views_and_folders_are_reachable_in_the_tree() -> None:
    model: ArchitectureModel = reporting_model()
    folder: ViewFolder = ViewFolder(uuid4(), "Дополнительно")
    view: View = View(uuid4(), "Дополнительный вид", folder.id, "VIEW-01")
    edited: ArchitectureModel = apply_command(
        apply_command(model, PutFolder(folder)), PutView(view)
    )
    assert edited.tree_order == (*model.tree_order, folder.id, view.id)
    assert validate_model(edited).valid
    assert not validate_model(replace(edited, tree_order=model.tree_order)).valid


def test_substantive_object_edit_invalidates_only_dependent_quality_and_approval() -> None:
    model: ArchitectureModel = reporting_model()
    relation: Relationship = model.relationships[0]
    endpoint: ArchitectureObject = next(
        item for item in model.objects if item.id == relation.source_id
    )
    approved: ArchitectureModel = replace(
        model,
        relationships=tuple(
            replace(
                item,
                quality=Quality(QualityStatus.CONFIRMED, "Earlier"),
                approval=Approval(ApprovalStatus.APPROVED, "Earlier"),
            )
            for item in model.relationships
        ),
    )
    edited: ArchitectureModel = apply_command(approved, PutObject(replace(endpoint, attributes=())))
    before: Relationship
    after: Relationship
    for before, after in zip(approved.relationships, edited.relationships, strict=True):
        if endpoint.id in (
            before.source_id,
            before.target_id,
            before.semantics.interface_id,
            *before.semantics.data_ids,
        ):
            assert after.quality.status == QualityStatus.NEEDS_REVIEW
            assert after.approval.status == ApprovalStatus.NOT_REQUESTED
        else:
            assert after == before
