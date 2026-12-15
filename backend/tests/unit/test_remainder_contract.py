import json
from hashlib import sha256
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.models.inbound.answer_review import AssumptionContent
from solution_architect_ai.application.models.inbound.clarification_models import (
    AssumptionDetails,
    NewRemainder,
    ReplaceAssumption,
    RetainedRemainder,
)
from solution_architect_ai.persistence.clarifications.operation_log import command_digest


def content() -> AssumptionContent:
    return AssumptionContent(
        text="Local AD",
        basis="Architect choice",
        scope="Office",
        assumption=AssumptionDetails(
            responsible="Ivan",
            verification_condition="Pilot",
            consequences="Delay",
            mitigation="Fallback",
        ),
        open_remainder="Which cloud login?",
    )


def test_historical_replacement_payload_and_digest_remain_compatible() -> None:
    operation: UUID = uuid4()
    target: UUID = uuid4()
    legacy: dict[str, object] = {
        "operation_id": str(operation),
        "expected_revision": 1,
        "reason": "Narrow scope",
        "text": "Local AD",
        "basis": "Architect choice",
        "scope": "Office",
        "assumption": {
            "responsible": "Ivan",
            "verification_condition": "Pilot",
            "consequences": "Delay",
            "mitigation": "Fallback",
        },
        "open_remainder": "Which cloud login?",
    }
    restored: ReplaceAssumption = ReplaceAssumption.model_validate(legacy)
    assert restored.model_dump(mode="json") == legacy
    expected: str = sha256(
        json.dumps(
            {"kind": "replace", "target": str(target), "command": legacy}, sort_keys=True
        ).encode()
    ).hexdigest()
    assert command_digest("replace", target, restored) == expected
    proposal: AssumptionContent = content()
    assert "remainder" not in proposal.model_dump()
    assert AssumptionContent.model_validate_json(proposal.model_dump_json()) == proposal


def test_new_and_retained_remainders_have_distinct_explicit_contracts() -> None:
    retained: AssumptionContent = content().model_copy(
        update={
            "open_remainder": None,
            "remainder": RetainedRemainder(
                kind="retain", question_id=uuid4(), expected_revision=3, text="Cloud login?"
            ),
        }
    )
    assert AssumptionContent.model_validate_json(retained.model_dump_json()) == retained
    created: AssumptionContent = retained.model_copy(
        update={"remainder": NewRemainder(kind="new", text="Remote office login?")}
    )
    assert created.remainder is not None
    assert created.remainder.kind == "new"
    with pytest.raises(ValidationError, match="Choose one remainder action"):
        content().model_copy(update={"remainder": created.remainder})
    with pytest.raises(ValidationError, match="expected_revision"):
        AssumptionContent.model_validate(
            content().model_dump()
            | {
                "open_remainder": None,
                "remainder": {"kind": "retain", "question_id": uuid4(), "text": "Cloud?"},
            }
        )
