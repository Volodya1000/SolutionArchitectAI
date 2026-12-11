from dataclasses import replace
from uuid import UUID

import pytest

from backend.test_helpers.architecture_pin_boundaries import (
    changed_inline_pin,
    pinned_boundary_model,
)
from solution_architect_ai.application.internal.architecture.analysis.analysis_mapping import (
    source_pin_id,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    LocatorView,
    SourceRef,
)
from solution_architect_ai.domain.architecture.commands import PutObject
from solution_architect_ai.domain.architecture.common import EntityRevision, Provenance
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    ObjectKind,
)
from solution_architect_ai.domain.architecture.operations import apply_command
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.domain.requirements import EvidenceStatus


@pytest.mark.parametrize("owner", ["requirement", "rule", "analysis"])
@pytest.mark.parametrize("changed_field", ["document_id", "version_id", "sha256"])
def test_inline_source_identity_cannot_contradict_catalogue_origin(
    owner: str, changed_field: str
) -> None:
    model: ArchitectureModel = pinned_boundary_model(UUID(int=1))
    changed: ArchitectureModel = changed_inline_pin(model, owner, changed_field)
    expected_field: str = (
        f"{'analysis.sources' if owner == 'analysis' else 'evidence'}.{changed_field}"
    )
    assert any(
        issue.code == "source_origin_mismatch" and issue.field == expected_field
        for issue in validate_model(changed).issues
    )


def test_inline_display_fields_may_differ_within_same_evidence() -> None:
    model: ArchitectureModel = pinned_boundary_model(UUID(int=1))
    pin: SourcePin = replace(
        model.requirements[0].evidence[0],
        alias="Another section",
        path="display/path",
        section="Section2",
    )
    changed: ArchitectureModel = replace(
        model, requirements=(replace(model.requirements[0], evidence=(pin,)),)
    )
    assert validate_model(changed).valid


@pytest.mark.parametrize(
    "field", ["fragment_id", "locator", "quote", "parser_version", "parse_digest"]
)
@pytest.mark.parametrize("owner", ["requirement", "rule", "analysis"])
def test_same_pin_id_cannot_designate_different_evidence(field: str, owner: str) -> None:
    model: ArchitectureModel = pinned_boundary_model(UUID(int=1))
    pin: SourcePin = model.requirements[0].evidence[0]
    pin = substitute_evidence(pin, field)
    changed: ArchitectureModel
    if owner == "requirement":
        changed = replace(model, requirements=(replace(model.requirements[0], evidence=(pin,)),))
    elif owner == "rule":
        changed = replace(model, rules=(replace(model.rules[0], evidence=(pin,)),))
    else:
        assert model.analysis is not None
        changed = replace(model, analysis=replace(model.analysis, sources=(pin,)))
    assert any(issue.code == "source_evidence_mismatch" for issue in validate_model(changed).issues)


def test_pin_identity_binds_fragment_even_when_quotes_match_and_excludes_verification_labels() -> (
    None
):
    source: SourceRef = SourceRef(
        file_id=UUID(int=1),
        version_id=UUID(int=2),
        sha256="a" * 64,
        fragment_id=str(UUID(int=3)),
        locator=LocatorView(kind="lines", start=1, end=1, section="", path=""),
        quote="Repeated text",
        status=EvidenceStatus.UNVERIFIED,
        reason="Not yet verified",
    )
    verified: SourceRef = source.model_copy(
        update={"status": EvidenceStatus.VERIFIED, "reason": None}
    )
    assert source_pin_id(source) == source_pin_id(verified)
    other: SourceRef = source.model_copy(update={"fragment_id": str(UUID(int=4))})
    assert source_pin_id(source) != source_pin_id(other)


@pytest.mark.parametrize("missing", ["requirement", "source"])
def test_explicit_fact_requires_typed_requirement_and_its_evidence(missing: str) -> None:
    model: ArchitectureModel = pinned_boundary_model(UUID(int=1))
    fact: ArchitectureObject = ArchitectureObject(
        UUID(int=900),
        "Sales data",
        ObjectKind.DATA,
        Provenance(
            "source_fact",
            "Architect",
            source_ids=() if missing == "source" else (model.sources[0].id,),
            requirement_refs=()
            if missing == "requirement"
            else (EntityRevision(model.requirements[0].id, 1),),
        ),
    )
    assert any(
        issue.code == "fact_evidence_missing"
        for issue in validate_model(apply_command(model, PutObject(fact))).issues
    )


def substitute_evidence(pin: SourcePin, field: str) -> SourcePin:
    if field == "fragment_id":
        return replace(pin, fragment_id=UUID(int=700))
    if field == "locator":
        return replace(pin, locator=SourceLocator(LocatorKind.LINES, 2, 3))
    if field == "quote":
        return replace(pin, quote="Substituted evidence")
    if field == "parser_version":
        return replace(pin, parser_version="other-parser")
    return replace(pin, parse_digest="d" * 64)
