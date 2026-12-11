from typing import Final
from uuid import UUID

import pytest
from pydantic import TypeAdapter, ValidationError

from solution_architect_ai.application.models.inbound.formal_check_models import (
    ConfirmManualCoverage,
    ConfirmRiskVerification,
    DeclaredCheck,
)

IDENTITY: Final[str] = str(UUID(int=1))


@pytest.mark.parametrize("confirmation", [False, 1, "true", None])
def test_manual_coverage_requires_literal_human_confirmation(confirmation: object) -> None:
    with pytest.raises(ValidationError) as failure:
        ConfirmManualCoverage.model_validate(
            {
                "operation_id": IDENTITY,
                "source": {"kind": "draft", "version": 1, "digest": "a" * 64},
                "requirement": {"id": IDENTITY, "revision": 1},
                "subjects": [{"kind": "relationship", "id": IDENTITY, "revision": 1}],
                "basis": "A human checked the uploaded protocol.",
                "source_ids": [IDENTITY],
                "confirm_coverage": confirmation,
            }
        )
    assert failure.value.errors()[0]["loc"] == ("confirm_coverage",)


def test_declared_rule_rejects_arbitrary_fields_and_invalid_clock_values() -> None:
    declaration: dict[str, object] = {
        "kind": "attribute_equals",
        "subject": {"kind": "object", "id": IDENTITY},
        "attribute": "__class__",
        "value": "Anything",
    }
    adapter: TypeAdapter[DeclaredCheck] = TypeAdapter(DeclaredCheck)
    with pytest.raises(ValidationError) as field:
        adapter.validate_python(declaration)
    assert field.value.errors()[0]["loc"] == ("attribute_equals", "attribute")
    with pytest.raises(ValidationError) as clock:
        adapter.validate_python(
            {
                "kind": "time_not_after",
                "subject": {"kind": "relationship", "id": IDENTITY},
                "attribute": "readiness",
                "latest": "25:00",
                "time_basis": "UTC / operating day",
                "day_offset": 0,
            }
        )
    assert clock.value.errors()[0]["loc"] == ("time_not_after", "latest")


@pytest.mark.parametrize("confirmation", [False, 1, "true", None])
def test_risk_verification_requires_its_own_explicit_confirmation(confirmation: object) -> None:
    with pytest.raises(ValidationError) as failure:
        ConfirmRiskVerification.model_validate(
            {
                "operation_id": IDENTITY,
                "source": {"kind": "draft", "version": 1, "digest": "a" * 64},
                "risk": {
                    "id": IDENTITY,
                    "decision_id": IDENTITY,
                    "analysis_run_id": IDENTITY,
                    "cycle": 0,
                    "analysis_digest": "b" * 64,
                },
                "evidence": {
                    "subjects": [{"kind": "relationship", "id": IDENTITY, "revision": 1}],
                    "basis": "The attached test protocol was reviewed.",
                    "source_pins": [
                        {
                            "id": IDENTITY,
                            "document_id": IDENTITY,
                            "version_id": IDENTITY,
                            "sha256": "c" * 64,
                        }
                    ],
                },
                "confirm_verification": confirmation,
            }
        )
    assert failure.value.errors()[0]["loc"] == ("confirm_verification",)


@pytest.mark.parametrize("day_offset", [True, 1.0, "1"])
def test_declared_day_is_an_explicit_integer(day_offset: object) -> None:
    with pytest.raises(ValidationError) as failure:
        TypeAdapter(DeclaredCheck).validate_python(
            {
                "kind": "time_not_after",
                "subject": {"kind": "relationship", "id": IDENTITY},
                "attribute": "readiness",
                "latest": "06:15",
                "time_basis": "UTC",
                "day_offset": day_offset,
            }
        )
    assert failure.value.errors()[0]["loc"] == ("time_not_after", "day_offset")
