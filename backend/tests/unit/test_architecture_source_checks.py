from dataclasses import replace
from uuid import UUID

import pytest

from solution_architect_ai.domain.architecture.checks import CheckOutcome, CheckResult, Freshness
from solution_architect_ai.domain.architecture.common import SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.source_identity import (
    evidence_identity,
    source_pin_input_digest,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator


def complete_pin() -> SourcePin:
    locator: SourceLocator = SourceLocator(LocatorKind.LINES, 1, 1)
    return SourcePin(
        evidence_identity(UUID(int=1), UUID(int=2), "a" * 64, UUID(int=3), locator, "Sales"),
        UUID(int=1),
        UUID(int=2),
        "a" * 64,
        fragment_id=UUID(int=3),
        locator=locator,
        quote="Sales",
        parser_version="documents-v1",
        parse_digest="b" * 64,
        media_type="text/plain",
        original_name="source.txt",
        size_bytes=5,
    )


@pytest.mark.parametrize(
    "changed", ["quote", "fragment", "locator", "document", "version", "sha256"]
)
def test_catalogue_pin_cannot_change_evidence_while_retaining_its_id(changed: str) -> None:
    pin: SourcePin = complete_pin()
    if changed == "document":
        pin = replace(pin, document_id=UUID(int=5))
    elif changed == "version":
        pin = replace(pin, version_id=UUID(int=6))
    elif changed == "sha256":
        pin = replace(pin, sha256="d" * 64)
    elif changed == "quote":
        pin = replace(pin, quote="Another valid quote")
    elif changed == "fragment":
        pin = replace(pin, fragment_id=UUID(int=4))
    else:
        pin = replace(pin, locator=SourceLocator(LocatorKind.LINES, 2, 2))
    model: ArchitectureModel = ArchitectureModel(UUID(int=10), "Catalogue", sources=(pin,))
    assert [
        (issue.code, issue.entity_id, issue.field) for issue in validate_model(model).issues
    ] == [("source_identity_mismatch", pin.id, "sources.id")]


def checked_catalogue(pin: SourcePin) -> ArchitectureModel:
    check: CheckResult = CheckResult(
        UUID(int=11),
        "Source",
        "Saved parse",
        CheckOutcome.PASSED,
        method="original_bytes_and_saved_parse",
        subject_refs=(SubjectRef(SubjectKind.SOURCE, pin.id),),
        source_ids=(pin.id,),
        evaluated_scope=(pin.id,),
        freshness=Freshness.CURRENT,
        validator_id="immutable_source_pin",
        validator_version="2",
        input_digest=source_pin_input_digest(pin),
    )
    return ArchitectureModel(UUID(int=10), "Checked catalogue", sources=(pin,), checks=(check,))


@pytest.mark.parametrize("changed", ["digest", "scope", "subject", "source"])
def test_current_passed_source_check_requires_the_digest_of_its_exact_pin(changed: str) -> None:
    model: ArchitectureModel = checked_catalogue(complete_pin())
    check: CheckResult = model.checks[0]
    if changed == "scope":
        check = replace(check, evaluated_scope=())
    elif changed == "subject":
        check = replace(check, subject_refs=())
    elif changed == "source":
        check = replace(check, source_ids=())
    else:
        check = replace(check, input_digest="f" * 64)
    assert [
        (issue.entity_id, issue.field)
        for issue in validate_model(replace(model, checks=(check,))).issues
        if issue.code == "source_check_input_mismatch"
    ] == [(check.id, "input_digest")]


def test_current_source_check_remains_valid_after_display_changes() -> None:
    pin: SourcePin = complete_pin()
    model: ArchitectureModel = checked_catalogue(pin)
    assert validate_model(model).valid
    display: SourcePin = replace(
        pin, alias="Display alias", path="display/path", section="Display section"
    )
    assert source_pin_input_digest(display) == model.checks[0].input_digest
    assert validate_model(replace(model, sources=(display,))).valid


@pytest.mark.parametrize(
    "changed_pin",
    [
        replace(complete_pin(), parser_version="documents-v2"),
        replace(complete_pin(), parse_digest="c" * 64),
        replace(complete_pin(), media_type="text/markdown"),
        replace(complete_pin(), original_name="other.txt"),
        replace(complete_pin(), size_bytes=6),
    ],
    ids=["parser", "parse-digest", "media-type", "name", "size"],
)
def test_changed_source_metadata_invalidates_a_saved_check(changed_pin: SourcePin) -> None:
    model: ArchitectureModel = checked_catalogue(complete_pin())
    changed: ArchitectureModel = replace(model, sources=(changed_pin,))
    assert [
        (issue.code, issue.entity_id, issue.field) for issue in validate_model(changed).issues
    ] == [("source_check_input_mismatch", model.checks[0].id, "input_digest")]


@pytest.mark.parametrize(
    "pin",
    [
        replace(complete_pin(), fragment_id=None),
        replace(complete_pin(), locator=None),
        replace(complete_pin(), quote=None),
    ],
    ids=["fragment", "locator", "quote"],
)
def test_matching_digest_cannot_certify_incomplete_evidence(pin: SourcePin) -> None:
    model: ArchitectureModel = checked_catalogue(pin)
    assert [
        (issue.entity_id, issue.field)
        for issue in validate_model(model).issues
        if issue.code == "source_check_input_mismatch"
    ] == [(model.checks[0].id, "input_digest")]
