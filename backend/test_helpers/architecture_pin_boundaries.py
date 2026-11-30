from dataclasses import replace
from uuid import UUID

from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.requirements import RequirementCategory


def pinned_boundary_model(workspace_id: UUID) -> ArchitectureModel:
    pin: SourcePin = SourcePin(UUID(int=100), UUID(int=200), UUID(int=300), "a" * 64)
    requirement: Requirement = Requirement(
        UUID(int=400),
        1,
        "R-01",
        RequirementCategory.FUNCTIONAL,
        "Retain sales",
        "Retain sales",
        "needs_review",
        evidence=(pin,),
    )
    rule: ArchitectureRule = ArchitectureRule(
        UUID(int=500), 1, "SEC-01", "Protect sales", "Protect sales", True, evidence=(pin,)
    )
    snapshot: AnalysisSnapshot = AnalysisSnapshot(
        UUID(int=600), 0, 0, "b" * 64, (EntityRevision(requirement.id, 1),), sources=(pin,)
    )
    return ArchitectureModel(
        workspace_id,
        "Pinned model",
        sources=(pin,),
        requirements=(requirement,),
        rules=(rule,),
        analysis=snapshot,
    )


def changed_inline_pin(
    model: ArchitectureModel, owner: str, changed_field: str
) -> ArchitectureModel:
    pin: SourcePin = model.requirements[0].evidence[0]
    if changed_field == "document_id":
        pin = replace(pin, document_id=UUID(int=201))
    elif changed_field == "version_id":
        pin = replace(pin, version_id=UUID(int=301))
    else:
        pin = replace(pin, sha256="c" * 64)
    if owner == "requirement":
        return replace(model, requirements=(replace(model.requirements[0], evidence=(pin,)),))
    if owner == "rule":
        return replace(model, rules=(replace(model.rules[0], evidence=(pin,)),))
    snapshot: AnalysisSnapshot | None = model.analysis
    assert snapshot is not None
    return replace(model, analysis=replace(snapshot, sources=(pin,)))
