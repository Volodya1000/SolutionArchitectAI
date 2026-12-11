from dataclasses import replace
from typing import Final
from uuid import UUID

from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.checks import (
    CheckOutcome,
    CheckReport,
    CheckResult,
    Freshness,
)
from solution_architect_ai.domain.architecture.commands import MoveViewNode, PutObject, RenameObject
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.dependency_graph import dependent_subjects
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import (
    Approval,
    ApprovalStatus,
    ArchitectureModel,
    ArchitectureObject,
    Attribute,
    Decision,
    DecisionStatus,
    ObjectKind,
    Provenance,
    Quality,
    QualityStatus,
    Relationship,
    RelationshipKind,
    RelationshipSemantics,
    View,
    ViewNode,
)
from solution_architect_ai.domain.architecture.operations import apply_command
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.requirements import RequirementCategory

AUTHOR: Final[Provenance] = Provenance("manual", "Architect", basis=("Reviewed basis",))
CONFIRMED: Final[Quality] = Quality(QualityStatus.CONFIRMED, "Original evaluation")
APPROVED: Final[Approval] = Approval(ApprovalStatus.APPROVED, "Architect accepted", "old")


def architecture_object(
    number: int,
    *,
    owner_id: UUID | None = None,
    storage_id: UUID | None = None,
    platform_id: UUID | None = None,
) -> ArchitectureObject:
    return ArchitectureObject(
        UUID(int=number),
        f"Object {number}",
        ObjectKind.COMPONENT,
        AUTHOR,
        owner_id=owner_id,
        storage_id=storage_id,
        platform_id=platform_id,
        quality=CONFIRMED,
        approval=APPROVED,
    )


def current_check(number: int, *scope: UUID) -> CheckResult:
    return CheckResult(
        UUID(int=number),
        "Declared scope",
        "Original basis",
        result=CheckOutcome.PASSED,
        details="Historical details",
        quality=CONFIRMED,
        evaluated_scope=scope,
        freshness=Freshness.CURRENT,
        input_digest="old",
        method="manual",
    )


def test_rename_invalidates_dependent_check_without_erasing_historical_result() -> None:
    # Arrange: omitting check dependencies would leave a passed result current.
    shared: ArchitectureObject = architecture_object(1)
    independent: ArchitectureObject = architecture_object(2)
    check: CheckResult = current_check(101, shared.id)
    untouched: CheckResult = current_check(102, independent.id)
    previous: ArchitectureModel = ArchitectureModel(
        UUID(int=900), "Model", objects=(shared, independent), checks=(check, untouched)
    )

    # Act
    changed: ArchitectureModel = apply_command(previous, RenameObject(shared.id, "Renamed"))

    # Assert
    assert changed.checks[0].freshness == Freshness.STALE
    assert changed.checks[0].quality.status == QualityStatus.NEEDS_REVIEW
    assert changed.checks[0].result == CheckOutcome.PASSED
    assert changed.checks[0].details == "Historical details"
    assert changed.checks[0].basis == "Original basis"
    assert changed.checks[1] == untouched
    assert changed.objects[0].approval.status == ApprovalStatus.STALE
    assert changed.objects[0].approval.note == "Architect accepted"
    assert changed.objects[1] == independent
    assert previous.checks[0].freshness == Freshness.CURRENT


def test_stale_decision_keeps_accepted_status_and_provenance() -> None:
    shared: ArchitectureObject = architecture_object(1)
    decision: Decision = Decision(
        UUID(int=201),
        "Accepted proposal",
        "Alternative",
        AUTHOR,
        APPROVED,
        status=DecisionStatus.ACCEPTED,
        subject_refs=(SubjectRef(SubjectKind.OBJECT, shared.id),),
        freshness=Freshness.CURRENT,
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(shared,),
        decisions=(decision,),
    )

    changed: ArchitectureModel = apply_command(model, RenameObject(shared.id, "Renamed"))

    assert changed.decisions[0].status == DecisionStatus.ACCEPTED
    assert changed.decisions[0].freshness == Freshness.STALE
    assert changed.decisions[0].approval.status == ApprovalStatus.STALE
    assert changed.decisions[0].provenance == AUTHOR


def test_local_move_invalidates_only_renderer_check_and_exact_tree_approval() -> None:
    shared: ArchitectureObject = architecture_object(1)
    view: View = View(
        UUID(int=301),
        "View",
        UUID(int=302),
        "component",
        nodes=(ViewNode(UUID(int=303), shared.id),),
    )
    semantic: CheckResult = current_check(101, shared.id)
    renderer: CheckResult = replace(
        current_check(102),
        subject_refs=(SubjectRef(SubjectKind.VIEW, view.id),),
        layout_dependent=True,
    )
    independent: CheckResult = replace(
        current_check(103),
        subject_refs=(SubjectRef(SubjectKind.VIEW, UUID(int=304)),),
        layout_dependent=True,
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(shared,),
        views=(view,),
        checks=(semantic, renderer, independent),
    )

    changed: ArchitectureModel = apply_command(
        model, MoveViewNode(view.id, view.nodes[0].id, 12.0, 34.0)
    )

    assert changed.checks[0] == semantic
    assert changed.checks[1].freshness == Freshness.STALE
    assert changed.checks[2] == independent
    assert changed.objects == model.objects
    assert changed.views[0].nodes[0].x == 12.0
    assert changed.views[0].nodes[0].y == 34.0


def test_local_move_does_not_propagate_renderer_check_into_semantic_quality() -> None:
    shared: ArchitectureObject = replace(
        architecture_object(1),
        quality=replace(CONFIRMED, check_ids=(UUID(int=102),)),
    )
    view: View = View(
        UUID(int=301),
        "View",
        UUID(int=302),
        "component",
        nodes=(ViewNode(UUID(int=303), shared.id),),
    )
    semantic: CheckResult = current_check(101, shared.id)
    renderer: CheckResult = replace(
        current_check(102),
        subject_refs=(SubjectRef(SubjectKind.VIEW, view.id),),
        layout_dependent=True,
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(shared,),
        views=(view,),
        checks=(semantic, renderer),
    )

    changed: ArchitectureModel = apply_command(
        model,
        MoveViewNode(view.id, view.nodes[0].id, 12.0, 34.0),
    )

    assert changed.objects == model.objects
    assert changed.checks[0] == semantic
    assert changed.checks[1].freshness == Freshness.STALE


def test_owner_storage_platform_dependencies_reach_fixed_point_through_a_cycle() -> None:
    # Arrange: a one-level walk misses the last object and its check.
    first: ArchitectureObject = architecture_object(1, owner_id=UUID(int=4))
    second: ArchitectureObject = architecture_object(2, owner_id=first.id)
    third: ArchitectureObject = architecture_object(3, storage_id=second.id)
    fourth: ArchitectureObject = architecture_object(4, platform_id=third.id)
    previous: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(first, second, third, fourth),
        checks=(current_check(101, fourth.id),),
    )

    # Act
    changed: ArchitectureModel = apply_command(previous, RenameObject(first.id, "Renamed"))

    # Assert
    assert tuple(item.approval.status for item in changed.objects) == (
        ApprovalStatus.STALE,
        ApprovalStatus.STALE,
        ApprovalStatus.STALE,
        ApprovalStatus.STALE,
    )
    assert changed.checks[0].freshness == Freshness.STALE


def test_interface_change_invalidates_interaction_then_data_flow() -> None:
    # Arrange: missing interaction_id edges leave the flow current.
    interface: ArchitectureObject = replace(architecture_object(1), kind=ObjectKind.INTERFACE)
    source: ArchitectureObject = architecture_object(2)
    target: ArchitectureObject = architecture_object(3)
    interaction: Relationship = Relationship(
        UUID(int=11),
        "Call",
        RelationshipKind.INTERACTION,
        source.id,
        target.id,
        AUTHOR,
        RelationshipSemantics(interface_id=interface.id),
        quality=CONFIRMED,
        approval=APPROVED,
    )
    flow: Relationship = Relationship(
        UUID(int=12),
        "Flow",
        RelationshipKind.DATA_FLOW,
        source.id,
        target.id,
        AUTHOR,
        RelationshipSemantics(interaction_id=interaction.id),
        quality=CONFIRMED,
        approval=APPROVED,
    )
    previous: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(interface, source, target),
        relationships=(interaction, flow),
        checks=(current_check(101, flow.id),),
    )

    # Act
    changed: ArchitectureModel = apply_command(previous, PutObject(replace(interface, name="New")))

    # Assert
    assert changed.relationships[1].approval.status == ApprovalStatus.STALE
    assert changed.relationships[1].quality.status == QualityStatus.NEEDS_REVIEW
    assert changed.checks[0].freshness == Freshness.STALE


def test_import_invalidates_old_and_new_dependencies_despite_forged_current_states() -> None:
    # An old edge and a new edge alternate: walking either graph alone misses the check.
    first: ArchitectureObject = architecture_object(1)
    second: ArchitectureObject = architecture_object(2, owner_id=first.id)
    third: ArchitectureObject = architecture_object(3)
    check: CheckResult = current_check(101, third.id)
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(first, second, third),
        checks=(check,),
    )
    candidate: ArchitectureModel = replace(
        model,
        objects=(
            replace(first, name="Imported change", quality=CONFIRMED, approval=APPROVED),
            replace(second, owner_id=None),
            replace(third, owner_id=second.id),
        ),
    )

    changed: ArchitectureModel = invalidate_changes(model, candidate)

    assert changed.checks[0].freshness == Freshness.STALE
    assert changed.checks[0].result == CheckOutcome.PASSED
    assert tuple(value.approval.status for value in changed.objects) == (
        ApprovalStatus.STALE,
        ApprovalStatus.STALE,
        ApprovalStatus.STALE,
    )


def test_import_cannot_elevate_only_quality_approval_or_freshness() -> None:
    pending: ArchitectureObject = replace(
        architecture_object(1),
        quality=Quality(),
        approval=Approval(ApprovalStatus.PENDING, "Waiting for review"),
    )
    check: CheckResult = replace(current_check(101, pending.id), freshness=Freshness.STALE)
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(pending,),
        checks=(check,),
    )
    candidate: ArchitectureModel = replace(
        model,
        objects=(replace(pending, quality=CONFIRMED, approval=APPROVED),),
        checks=(replace(check, freshness=Freshness.CURRENT),),
    )

    assert invalidate_changes(model, candidate).objects == model.objects
    assert invalidate_changes(model, candidate).checks == model.checks


def test_dependent_subjects_resolves_typed_refs_without_crossing_independent_scopes() -> None:
    shared: ArchitectureObject = architecture_object(1)
    dependent: ArchitectureObject = replace(
        architecture_object(2),
        provenance=replace(AUTHOR, subject_refs=(SubjectRef(SubjectKind.OBJECT, shared.id),)),
    )
    independent: ArchitectureObject = architecture_object(3)
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(shared, dependent, independent),
        checks=(current_check(101, dependent.id), current_check(102, independent.id)),
    )

    affected: tuple[SubjectRef, ...] = dependent_subjects(
        model,
        (SubjectRef(SubjectKind.OBJECT, shared.id),),
    )

    assert set(affected) == {
        SubjectRef(SubjectKind.OBJECT, UUID(int=1)),
        SubjectRef(SubjectKind.OBJECT, UUID(int=2)),
        SubjectRef(SubjectKind.CHECK, UUID(int=101)),
    }
    assert len(affected) == 3
    assert not dependent_subjects(model, ())


def test_pending_approval_becomes_stale_and_repeated_invalidation_is_idempotent() -> None:
    pending: ArchitectureObject = replace(
        architecture_object(1),
        approval=Approval(ApprovalStatus.PENDING, "Review requested"),
    )
    model: ArchitectureModel = ArchitectureModel(UUID(int=900), "Model", objects=(pending,))
    candidate: ArchitectureModel = replace(model, objects=(replace(pending, name="Changed"),))

    changed: ArchitectureModel = invalidate_changes(model, candidate)

    assert changed.objects[0].approval.status == ApprovalStatus.STALE
    assert changed.objects[0].approval.note == "Review requested"
    assert invalidate_changes(model, changed) == changed
    assert invalidate_changes(changed, changed) == changed


def test_no_op_command_preserves_current_results_and_approval() -> None:
    shared: ArchitectureObject = architecture_object(1)
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(shared,),
        checks=(current_check(101, shared.id),),
    )

    assert apply_command(model, RenameObject(shared.id, shared.name)) == model
    assert apply_command(model, PutObject(shared)) == model


def test_first_import_does_not_grant_confirmed_quality_or_human_approval() -> None:
    empty: ArchitectureModel = ArchitectureModel(UUID(int=900), "Model")
    shared: ArchitectureObject = architecture_object(1)
    imported: ArchitectureModel = replace(
        empty,
        objects=(shared,),
        checks=(current_check(101, shared.id),),
    )

    changed: ArchitectureModel = invalidate_changes(empty, imported)

    assert changed.objects[0].quality.status == QualityStatus.NEEDS_REVIEW
    assert changed.objects[0].approval.status == ApprovalStatus.STALE
    assert changed.checks[0].freshness == Freshness.STALE
    assert changed.checks[0].details == "Historical details"


def test_changed_source_propagates_through_requirement_rule_and_decision_provenance() -> None:
    source: SourcePin = SourcePin(UUID(int=401), UUID(int=402), UUID(int=403), "a" * 64)
    requirement: Requirement = Requirement(
        UUID(int=501),
        1,
        "R-01",
        RequirementCategory.FUNCTIONAL,
        "Original text",
        "Normalized text",
        "accepted",
        evidence=(source,),
    )
    rule: ArchitectureRule = ArchitectureRule(
        UUID(int=601),
        1,
        "N-01",
        "Rule text",
        "Rule summary",
        True,
        evidence=(source,),
    )
    shared: ArchitectureObject = replace(
        architecture_object(1),
        provenance=replace(AUTHOR, requirement_refs=(EntityRevision(requirement.id, 1),)),
    )
    decision: Decision = Decision(
        UUID(int=201),
        "Accepted proposal",
        "Alternative",
        replace(AUTHOR, rule_refs=(EntityRevision(rule.id, 1),)),
        APPROVED,
        status=DecisionStatus.ACCEPTED,
        freshness=Freshness.CURRENT,
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        sources=(source,),
        requirements=(requirement,),
        rules=(rule,),
        objects=(shared,),
        decisions=(decision,),
        checks=(current_check(101, shared.id),),
    )

    changed: ArchitectureModel = invalidate_changes(
        model,
        replace(model, sources=(replace(source, sha256="b" * 64),)),
    )

    assert changed.objects[0].quality.status == QualityStatus.NEEDS_REVIEW
    assert changed.checks[0].freshness == Freshness.STALE
    assert changed.decisions[0].freshness == Freshness.STALE
    assert changed.decisions[0].status == DecisionStatus.ACCEPTED


def test_reordering_semantic_sets_preserves_current_results_and_approval() -> None:
    source: ArchitectureObject = replace(
        architecture_object(1),
        attributes=(Attribute("a", 1), Attribute("b", 2)),
        provenance=replace(AUTHOR, source_ids=(UUID(int=401), UUID(int=402))),
    )
    target: ArchitectureObject = architecture_object(2)
    flow: Relationship = Relationship(
        UUID(int=11),
        "Flow",
        RelationshipKind.DATA_FLOW,
        source.id,
        target.id,
        AUTHOR,
        RelationshipSemantics(data_ids=(UUID(int=3), UUID(int=4))),
        quality=CONFIRMED,
        approval=APPROVED,
    )
    check: CheckResult = current_check(101, source.id, flow.id)
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(source, target),
        relationships=(flow,),
        checks=(check,),
        check_report=CheckReport("manual", APPROVED),
    )
    candidate: ArchitectureModel = replace(
        model,
        objects=(
            replace(
                source,
                attributes=tuple(reversed(source.attributes)),
                provenance=replace(
                    source.provenance, source_ids=tuple(reversed(source.provenance.source_ids))
                ),
            ),
            target,
        ),
        relationships=(
            replace(flow, semantics=replace(flow.semantics, data_ids=(UUID(int=4), UUID(int=3)))),
        ),
        checks=(replace(check, evaluated_scope=(flow.id, source.id)),),
    )

    changed: ArchitectureModel = invalidate_changes(model, candidate)

    assert changed.objects == candidate.objects
    assert changed.relationships == candidate.relationships
    assert changed.checks == candidate.checks
    assert changed.check_report == model.check_report


def test_invalidation_preserves_differing_duplicate_records_for_validation() -> None:
    empty: ArchitectureModel = ArchitectureModel(UUID(int=900), "Model")
    first: ArchitectureObject = architecture_object(1)
    second: ArchitectureObject = replace(first, name="Different duplicate")
    candidate: ArchitectureModel = replace(empty, objects=(first, second))

    changed: ArchitectureModel = invalidate_changes(empty, candidate)

    assert tuple(value.name for value in changed.objects) == ("Object 1", "Different duplicate")
    assert len(changed.objects) == 2
    assert any(issue.code == "duplicate_id" for issue in validate_model(changed).issues)


def test_report_approval_preserves_selection_sets_but_tracks_tree_order_and_analysis_content() -> (
    None
):
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        selected_object_ids=(UUID(int=1), UUID(int=2)),
        tree_order=(UUID(int=301), UUID(int=302)),
        check_report=CheckReport("manual", APPROVED),
        analysis=AnalysisSnapshot(UUID(int=701), 0, 0, "old", ()),
    )
    selection_reorder: ArchitectureModel = replace(
        model, selected_object_ids=(UUID(int=2), UUID(int=1))
    )
    tree_reorder: ArchitectureModel = replace(model, tree_order=(UUID(int=302), UUID(int=301)))
    analysis_change: ArchitectureModel = replace(
        model, analysis=AnalysisSnapshot(UUID(int=701), 1, 0, "new", ())
    )

    assert invalidate_changes(model, selection_reorder).check_report.approval == APPROVED
    assert (
        invalidate_changes(model, tree_reorder).check_report.approval.status == ApprovalStatus.STALE
    )
    assert (
        invalidate_changes(model, analysis_change).check_report.approval.status
        == ApprovalStatus.STALE
    )


def test_imported_quality_keeps_check_association_and_new_basis() -> None:
    shared: ArchitectureObject = replace(
        architecture_object(1),
        quality=replace(CONFIRMED, input_digest="trusted-old"),
    )
    model: ArchitectureModel = ArchitectureModel(UUID(int=900), "Model", objects=(shared,))
    added_check: CheckResult = current_check(102)
    candidate: ArchitectureModel = replace(
        model,
        objects=(
            replace(
                shared,
                quality=Quality(
                    QualityStatus.CONFIRMED,
                    "New documentary basis",
                    (added_check.id,),
                    "forged-new",
                ),
            ),
        ),
        checks=(added_check,),
    )

    changed: ArchitectureModel = invalidate_changes(model, candidate)

    assert validate_model(changed).valid
    assert changed.objects[0].quality.check_ids == (UUID(int=102),)
    assert changed.objects[0].quality.basis == "New documentary basis"
    assert changed.objects[0].quality.input_digest == "trusted-old"
    assert changed.objects[0].quality.status == QualityStatus.NEEDS_REVIEW
    assert changed.objects[0].approval.status == ApprovalStatus.STALE
    assert invalidate_changes(model, changed) == changed
    assert invalidate_changes(changed, changed) == changed

    revalidated: ArchitectureModel = replace(
        changed,
        objects=(
            replace(
                changed.objects[0],
                quality=replace(
                    changed.objects[0].quality,
                    status=QualityStatus.CONFIRMED,
                ),
            ),
        ),
    )
    reevaluated: ArchitectureModel = invalidate_changes(
        revalidated,
        replace(
            revalidated,
            checks=(replace(revalidated.checks[0], details="Different check findings"),),
        ),
    )

    assert reevaluated.objects[0].quality.status == QualityStatus.NEEDS_REVIEW
    assert reevaluated.objects[0].quality.check_ids == (UUID(int=102),)


def test_check_quality_keeps_associations_and_tracks_linked_check_changes() -> None:
    linked: CheckResult = current_check(102)
    aggregate: CheckResult = current_check(101)
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        checks=(aggregate, linked),
    )
    candidate: ArchitectureModel = replace(
        model,
        checks=(
            replace(
                aggregate,
                quality=Quality(
                    QualityStatus.CONFIRMED,
                    "Combined check basis",
                    (linked.id,),
                    "forged-new",
                ),
            ),
            linked,
        ),
    )

    changed: ArchitectureModel = invalidate_changes(model, candidate)

    assert changed.checks[0].quality.check_ids == (UUID(int=102),)
    assert changed.checks[0].quality.basis == "Combined check basis"
    assert changed.checks[0].freshness == Freshness.STALE
    assert invalidate_changes(model, changed) == changed
    revalidated: ArchitectureModel = replace(
        changed,
        checks=(
            replace(changed.checks[0], freshness=Freshness.CURRENT),
            linked,
        ),
    )
    reevaluated: ArchitectureModel = invalidate_changes(
        revalidated,
        replace(
            revalidated,
            checks=(revalidated.checks[0], replace(linked, details="Different findings")),
        ),
    )

    assert reevaluated.checks[0].freshness == Freshness.STALE


def test_imported_quality_status_and_digest_alone_cannot_grant_freshness() -> None:
    original_quality: Quality = Quality(QualityStatus.NEEDS_REVIEW, "Known basis", (), "known-old")
    shared: ArchitectureObject = replace(architecture_object(1), quality=original_quality)
    check: CheckResult = replace(
        current_check(101), quality=original_quality, freshness=Freshness.STALE
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=900),
        "Model",
        objects=(shared,),
        checks=(check,),
    )
    forged: Quality = replace(
        original_quality, status=QualityStatus.CONFIRMED, input_digest="forged-new"
    )
    candidate: ArchitectureModel = replace(
        model,
        objects=(replace(shared, quality=forged),),
        checks=(replace(check, quality=forged, freshness=Freshness.CURRENT),),
    )

    changed: ArchitectureModel = invalidate_changes(model, candidate)

    assert changed.objects[0].quality == original_quality
    assert changed.checks[0].quality == original_quality
    assert changed.checks[0].freshness == Freshness.STALE
