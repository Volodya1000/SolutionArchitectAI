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


@pytest.mark.parametrize("changed", ["quote", "fragment", "locator"])
def test_catalogue_pin_cannot_change_evidence_while_retaining_its_id(changed: str) -> None:
    pin: SourcePin = complete_pin()
    if changed == "quote":
        pin = replace(pin, quote="Another valid quote")
    elif changed == "fragment":
        pin = replace(pin, fragment_id=UUID(int=4))
    else:
        pin = replace(pin, locator=SourceLocator(LocatorKind.LINES, 2, 2))
    model: ArchitectureModel = ArchitectureModel(UUID(int=10), "Catalogue", sources=(pin,))
    assert any(issue.code == "source_identity_mismatch" for issue in validate_model(model).issues)


@pytest.mark.parametrize("changed", ["digest", "scope", "subject", "source"])
def test_current_passed_source_check_requires_the_digest_of_its_exact_pin(changed: str) -> None:
    pin: SourcePin = complete_pin()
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
        input_digest="f" * 64,
    )
    if changed == "scope":
        check = replace(check, input_digest=source_pin_input_digest(pin), evaluated_scope=())
    elif changed == "subject":
        check = replace(check, input_digest=source_pin_input_digest(pin), subject_refs=())
    elif changed == "source":
        check = replace(check, input_digest=source_pin_input_digest(pin), source_ids=())
    model: ArchitectureModel = ArchitectureModel(
        UUID(int=10), "Checked catalogue", sources=(pin,), checks=(check,)
    )
    assert any(
        issue.code == "source_check_input_mismatch" for issue in validate_model(model).issues
    )
    fixed: CheckResult = replace(
        check,
        input_digest=source_pin_input_digest(pin),
        source_ids=(pin.id,),
        subject_refs=(SubjectRef(SubjectKind.SOURCE, pin.id),),
        evaluated_scope=(pin.id,),
    )
    assert validate_model(replace(model, checks=(fixed,))).valid
    display: SourcePin = replace(
        pin, alias="Display alias", path="display/path", section="Display section"
    )
    assert source_pin_input_digest(display) == fixed.input_digest
    assert validate_model(replace(model, sources=(display,), checks=(fixed,))).valid
