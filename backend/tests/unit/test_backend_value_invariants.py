import json
from dataclasses import replace
from uuid import UUID

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.models.inbound.chat_dto import ChatCreate, StartRun
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.config.models import LLMSettings
from solution_architect_ai.domain.architecture.checks import CheckResult
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    ObjectKind,
    Provenance,
    Relationship,
    RelationshipKind,
    RendererProfile,
    View,
    ViewFolder,
    ViewNode,
)
from solution_architect_ai.domain.architecture.requirements import Requirement, RequirementCoverage
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.persistence.architecture.codec import decode_model, encode_model


@pytest.mark.parametrize("collection", ["objects", "relationships", "decisions"])
@pytest.mark.parametrize("revision", [0, -1])
def test_imported_nonpositive_revisions_remain_editable_but_invalid(
    collection: str, revision: int
) -> None:
    provenance: Provenance = Provenance("manual", "Architect")
    item: ArchitectureObject = ArchitectureObject(
        UUID(int=1), "System", ObjectKind.SYSTEM, provenance
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=99),
        "Candidate",
        objects=(item,),
        relationships=(
            Relationship(
                UUID(int=2), "Link", RelationshipKind.ASSOCIATION, item.id, item.id, provenance
            ),
        ),
        decisions=(Decision(UUID(int=3), "Proposal", "Alternative", provenance),),
    )
    raw: str = encode_model(model)
    payload: dict[str, object] = json.loads(raw)
    records: object = payload[collection]
    assert isinstance(records, list)
    records[0]["revision"] = revision
    decoded: DecodedModel = decode_model(json.dumps(payload))

    assert decoded.model is not None
    assert not decoded.validation.valid
    assert any(
        issue.code == "invalid_revision" and issue.field == "revision"
        for issue in decoded.validation.issues
    )
    assert decode_model(encode_model(decoded.model)).model == decoded.model


def test_visual_identity_cannot_collide_with_runtime_catalogue() -> None:
    item: ArchitectureObject = ArchitectureObject(
        UUID(int=1), "System", ObjectKind.SYSTEM, Provenance("manual", "Architect")
    )
    folder: ViewFolder = ViewFolder(UUID(int=2), "Folder")
    view: View = View(
        UUID(int=3), "View", folder.id, "logical", nodes=(ViewNode(UUID(int=4), item.id),)
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=99),
        "Candidate",
        objects=(item,),
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
        checks=(CheckResult(UUID(int=4), "Check", "Basis"),),
    )

    assert any(
        issue.code == "duplicate_id" and issue.entity_id == UUID(int=4)
        for issue in validate_model(model).issues
    )


@pytest.mark.parametrize(
    "coverage",
    [
        RequirementCoverage(True, -1, 999),
        RequirementCoverage(True, 2, 1),
        RequirementCoverage(False, 1, 2),
    ],
)
def test_imported_coverage_counts_are_diagnosed(coverage: RequirementCoverage) -> None:
    requirement: Requirement = Requirement(
        UUID(int=1),
        1,
        None,
        RequirementCategory.FUNCTIONAL,
        "Original",
        "Normalized",
        "needs_review",
        coverage=coverage,
    )
    decoded: DecodedModel = decode_model(
        encode_model(ArchitectureModel(UUID(int=99), "Candidate", requirements=(requirement,)))
    )

    assert decoded.model is not None
    assert any(issue.field.startswith("coverage") for issue in decoded.validation.issues)


def test_unknown_requirement_status_and_invalid_renderer_scale_are_diagnosed() -> None:
    requirement: Requirement = Requirement(
        UUID(int=1),
        1,
        None,
        RequirementCategory.FUNCTIONAL,
        "Original",
        "Normalized",
        "impossible_status",
    )
    folder: ViewFolder = ViewFolder(UUID(int=2), "Folder")
    view: View = View(
        UUID(int=3), "View", folder.id, "logical", renderer=RendererProfile(scale=-42)
    )
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=99),
        "Candidate",
        requirements=(requirement,),
        folders=(folder,),
        views=(view,),
        tree_order=(folder.id, view.id),
    )
    issues: tuple[ValidationIssue, ...] = validate_model(model).issues

    assert any(issue.field == "status" and issue.entity_id == requirement.id for issue in issues)
    assert any(issue.field == "renderer.scale" and issue.entity_id == view.id for issue in issues)
    assert validate_model(
        replace(model, requirements=(), views=(replace(view, renderer=RendererProfile()),))
    ).valid


def test_config_rejects_output_budget_consumed_by_service_tokens() -> None:
    with pytest.raises(ValidationError, match="budget"):
        LLMSettings(context_window=4096, output_limit=128, service_tokens=256)


@pytest.mark.parametrize("text", ["before\0after", "\0"])
def test_chat_text_rejects_postgresql_nul(text: str) -> None:
    with pytest.raises(ValidationError, match="U\\+0000"):
        StartRun(command_id=UUID(int=1), content=text)
    with pytest.raises(ValidationError, match="U\\+0000"):
        ChatCreate(title=text)
