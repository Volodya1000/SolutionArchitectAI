from dataclasses import replace
from typing import Final
from uuid import UUID

import pytest

from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.checks import CheckOutcome, CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import (
    Approval,
    ApprovalStatus,
    EntityRevision,
    Provenance,
    Quality,
    QualityStatus,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.invalidation import invalidate_changes
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    DecisionStatus,
    ObjectKind,
    Relationship,
    RelationshipKind,
)
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.architecture.source_identity import evidence_identity
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.requirements import RequirementCategory

REQUIREMENT: Final[UUID] = UUID(int=100)
RULE: Final[UUID] = UUID(int=101)
BASE_OBJECT: Final[UUID] = UUID(int=300)
DERIVED_OBJECT: Final[UUID] = UUID(int=301)
RELATIONSHIP: Final[UUID] = UUID(int=302)
DECISION: Final[UUID] = UUID(int=400)
CHECK: Final[UUID] = UUID(int=500)


def rich_model() -> ArchitectureModel:
    pin: SourcePin = SourcePin(
        evidence_identity(UUID(int=201), UUID(int=202), "a" * 64, None, None, "Original evidence"),
        UUID(int=201),
        UUID(int=202),
        "a" * 64,
        quote="Original evidence",
    )
    requirement: Requirement = Requirement(
        REQUIREMENT,
        1,
        "R-01",
        RequirementCategory.FUNCTIONAL,
        "Retain 30 days",
        "Retain 30 days",
        "needs_review",
        evidence=(pin,),
    )
    rule: ArchitectureRule = ArchitectureRule(
        RULE, 1, "SEC-01", "Protect data", "Protect data", True, evidence=(pin,)
    )
    base: ArchitectureObject = ArchitectureObject(
        BASE_OBJECT, "Base", ObjectKind.COMPONENT, Provenance("manual", "Architect")
    )
    derived: ArchitectureObject = ArchitectureObject(
        DERIVED_OBJECT,
        "Derived",
        ObjectKind.COMPONENT,
        Provenance(
            "derived",
            "Architect",
            requirement_refs=(EntityRevision(REQUIREMENT, 1),),
            rule_refs=(EntityRevision(RULE, 1),),
            subject_refs=(SubjectRef(SubjectKind.OBJECT, BASE_OBJECT, 1),),
        ),
        quality=Quality(QualityStatus.CONFIRMED, "Earlier result", check_ids=(CHECK,)),
        approval=Approval(ApprovalStatus.APPROVED, "Earlier approval"),
    )
    relationship: Relationship = Relationship(
        RELATIONSHIP,
        "Association",
        RelationshipKind.ASSOCIATION,
        BASE_OBJECT,
        DERIVED_OBJECT,
        Provenance("manual", "Architect"),
    )
    decision: Decision = Decision(
        DECISION,
        "Accepted proposal",
        "Alternative",
        Provenance("manual", "Architect"),
        status=DecisionStatus.ACCEPTED,
        requirement_refs=(EntityRevision(REQUIREMENT, 1),),
        rule_refs=(EntityRevision(RULE, 1),),
        subject_refs=(
            SubjectRef(SubjectKind.OBJECT, BASE_OBJECT, 1),
            SubjectRef(SubjectKind.RELATIONSHIP, RELATIONSHIP, 1),
        ),
        freshness=Freshness.CURRENT,
    )
    check: CheckResult = CheckResult(
        CHECK,
        "Selected inputs",
        "Earlier basis",
        CheckOutcome.PASSED,
        "Historical details",
        subject_refs=(
            SubjectRef(SubjectKind.REQUIREMENT, REQUIREMENT, 1),
            SubjectRef(SubjectKind.OBJECT, BASE_OBJECT, 1),
            SubjectRef(SubjectKind.RELATIONSHIP, RELATIONSHIP, 1),
        ),
        rule_refs=(EntityRevision(RULE, 1),),
        freshness=Freshness.CURRENT,
        evaluated_scope=(BASE_OBJECT, DERIVED_OBJECT, RELATIONSHIP),
        input_digest="c" * 64,
        validator_id="structure",
        validator_version="1",
    )
    snapshot: AnalysisSnapshot = AnalysisSnapshot(
        UUID(int=600), 0, 0, "d" * 64, (EntityRevision(REQUIREMENT, 1),)
    )
    return ArchitectureModel(
        UUID(int=1),
        "Rich model",
        objects=(base, derived),
        relationships=(relationship,),
        sources=(pin,),
        requirements=(requirement,),
        rules=(rule,),
        decisions=(decision,),
        checks=(check,),
        analysis=snapshot,
    )


@pytest.mark.parametrize("change", ["text", "evidence"])
def test_real_requirement_invalidation_retains_valid_historical_basis(change: str) -> None:
    previous: ArchitectureModel = rich_model()
    assert validate_model(previous).valid
    requirement: Requirement = previous.requirements[0]
    if change == "text":
        requirement = replace(requirement, revision=2, normalized_text="Retain 60 days")
    else:
        requirement = replace(
            requirement,
            revision=2,
            evidence=(
                replace(
                    requirement.evidence[0],
                    id=evidence_identity(
                        requirement.evidence[0].document_id,
                        requirement.evidence[0].version_id,
                        requirement.evidence[0].sha256,
                        UUID(int=203),
                        None,
                        "New fragment evidence",
                    ),
                    quote="New fragment evidence",
                    fragment_id=UUID(int=203),
                ),
            ),
        )
    snapshot: AnalysisSnapshot | None = previous.analysis
    assert snapshot is not None
    candidate: ArchitectureModel = replace(
        previous,
        requirements=(requirement,),
        sources=previous.sources
        if change == "text"
        else (*previous.sources, *requirement.evidence),
        analysis=replace(
            snapshot, cycle=1, digest="e" * 64, requirement_refs=(EntityRevision(REQUIREMENT, 2),)
        ),
    )
    changed: ArchitectureModel = invalidate_changes(previous, candidate)
    assert changed.objects[1].quality.status == QualityStatus.NEEDS_REVIEW
    assert changed.objects[1].provenance == previous.objects[1].provenance
    assert changed.decisions[0].status == DecisionStatus.ACCEPTED
    assert changed.decisions[0].freshness == Freshness.STALE
    assert changed.decisions[0].requirement_refs == (EntityRevision(REQUIREMENT, 1),)
    assert changed.checks[0].freshness == Freshness.STALE
    assert changed.checks[0].result == CheckOutcome.PASSED
    assert changed.checks[0].details == "Historical details"
    assert changed.checks[0].subject_refs == previous.checks[0].subject_refs
    assert validate_model(changed).valid, validate_model(changed).issues


@pytest.mark.parametrize("target", ["object", "relationship", "rule"])
def test_real_object_relationship_and_rule_invalidation_accepts_old_input_revisions(
    target: str,
) -> None:
    previous: ArchitectureModel = rich_model()
    candidate: ArchitectureModel
    if target == "object":
        candidate = replace(
            previous,
            objects=(
                replace(previous.objects[0], revision=2, name="Updated base"),
                previous.objects[1],
            ),
        )
    elif target == "relationship":
        candidate = replace(
            previous,
            relationships=(
                replace(previous.relationships[0], revision=2, name="Updated association"),
            ),
        )
    else:
        candidate = replace(
            previous, rules=(replace(previous.rules[0], revision=2, text="Updated rule"),)
        )
    changed: ArchitectureModel = invalidate_changes(previous, candidate)
    assert changed.checks[0].freshness == Freshness.STALE
    assert changed.decisions[0].freshness == Freshness.STALE
    assert changed.decisions[0].status == DecisionStatus.ACCEPTED
    assert validate_model(changed).valid, validate_model(changed).issues


@pytest.mark.parametrize("owner", ["provenance", "check", "decision", "analysis"])
@pytest.mark.parametrize("revision", [0, 3])
def test_future_and_zero_requirement_references_remain_invalid(owner: str, revision: int) -> None:
    model: ArchitectureModel = rich_model()
    model = replace(model, requirements=(replace(model.requirements[0], revision=2),))
    if owner == "provenance":
        model = replace(
            model,
            objects=(
                model.objects[0],
                replace(
                    model.objects[1],
                    provenance=replace(
                        model.objects[1].provenance,
                        requirement_refs=(EntityRevision(REQUIREMENT, revision),),
                    ),
                ),
            ),
        )
    elif owner == "check":
        model = replace(
            model,
            checks=(
                replace(
                    model.checks[0],
                    freshness=Freshness.STALE,
                    subject_refs=(SubjectRef(SubjectKind.REQUIREMENT, REQUIREMENT, revision),),
                ),
            ),
        )
    elif owner == "decision":
        model = replace(
            model,
            decisions=(
                replace(
                    model.decisions[0],
                    freshness=Freshness.STALE,
                    requirement_refs=(EntityRevision(REQUIREMENT, revision),),
                ),
            ),
        )
    else:
        snapshot: AnalysisSnapshot | None = model.analysis
        assert snapshot is not None
        model = replace(
            model,
            analysis=replace(snapshot, requirement_refs=(EntityRevision(REQUIREMENT, revision),)),
        )
    expected_field: str = {
        "provenance": "provenance.requirement_refs",
        "check": "subject_refs",
        "decision": "requirement_refs",
        "analysis": "analysis.requirement_refs",
    }[owner]
    assert any(
        issue.field == expected_field and issue.code == "revision_mismatch"
        for issue in validate_model(model).issues
    )


@pytest.mark.parametrize("owner", ["check", "decision", "analysis"])
def test_current_results_and_selected_analysis_require_exact_current_revision(owner: str) -> None:
    model: ArchitectureModel = rich_model()
    model = replace(model, requirements=(replace(model.requirements[0], revision=2),))
    expected_field: str = {
        "check": "subject_refs",
        "decision": "requirement_refs",
        "analysis": "analysis.requirement_refs",
    }[owner]
    assert any(
        issue.field == expected_field and issue.code == "revision_mismatch"
        for issue in validate_model(model).issues
    )
