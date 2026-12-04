from pathlib import Path
from typing import Final

import pytest
from pydantic import JsonValue, TypeAdapter, ValidationError

from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.reliability_controls import control_case
from tools.design_evaluation.reliability_series import control_context
from tools.design_evaluation.reliability_variants import compact_pins, compact_schema, expand_pins
from tools.design_evaluation.runner import case_context

JSON: Final[TypeAdapter[JsonValue]] = TypeAdapter(JsonValue)


def test_projection_roundtrips_every_field_and_source_revision_for_all_nine_cases() -> None:
    case: EvaluationCase
    for case in load_dataset().cases:
        original: JsonValue = JSON.validate_json(case_context(case).manifest_json)
        pins: dict[str, JsonValue] = {}
        projected: JsonValue = compact_pins(original, pins)
        assert expand_pins(projected, pins) == original
        assert pins
        assert len(JSON.dump_json({"context": projected, "source_pins": pins})) < len(
            JSON.dump_json(original)
        )


def test_projection_refuses_colliding_source_id_instead_of_substituting_a_version() -> None:
    pins: dict[str, JsonValue] = {}
    pin: dict[str, JsonValue] = {
        "id": "pin",
        "document_id": "doc",
        "version_id": "v1",
        "fragment_id": "f",
        "parse_digest": "a",
    }
    compact_pins(pin, pins)
    with pytest.raises(ValueError, match="collision"):
        compact_pins(pin | {"version_id": "v2"}, pins)


def test_serving_schema_omissions_do_not_change_internal_contract() -> None:
    original: JsonValue = JSON.validate_python(DesignResponse.model_json_schema())
    serving: JsonValue = compact_schema(original)
    assert serving != original
    assert JSON.validate_python(DesignResponse.model_json_schema()) == original
    with pytest.raises(ValidationError, match="string_type"):
        DesignResponse.model_validate_json(
            '{"result":{"tag":"needs_input","question":{"statement":"q"},"gap":"g","dependent_decision":"d","available_evidence":[]}}',
            strict=True,
        )


@pytest.mark.parametrize("index", [1, 6, 8])
def test_held_out_names_are_repinned_without_changing_domain_identities(
    index: int, tmp_path: Path
) -> None:
    original: EvaluationCase = load_dataset().cases[index]
    perturbed: EvaluationCase = control_case(original, tmp_path / "control.json")
    assert [(item.id, item.revision) for item in perturbed.model.objects] == [
        (item.id, item.revision) for item in original.model.objects
    ]
    assert [(item.id, item.revision) for item in perturbed.model.requirements] == [
        (item.id, item.revision) for item in original.model.requirements
    ]
    assert [(item.id, item.revision, item.status) for item in perturbed.model.decisions] == [
        (item.id, item.revision, item.status) for item in original.model.decisions
    ]
    assert all(item.name.startswith("Neutral-") for item in perturbed.model.objects)
    assert {item.id for item in perturbed.model.sources}.isdisjoint(
        item.id for item in original.model.sources
    )
    assert len(perturbed.model.sources) == len(original.model.sources)
    assert perturbed.input.question != original.input.question
    before: JsonValue = JSON.validate_json(case_context(perturbed).manifest_json)
    after: JsonValue = JSON.validate_json(control_context(perturbed).manifest_json)
    assert isinstance(before, dict)
    assert isinstance(after, dict)
    aliases: JsonValue = before["aliases"]
    assert isinstance(aliases, list)
    assert after == before | {"aliases": list(reversed(aliases))}
    assert (
        load_dataset().manifest_sha256
        == "46ae052b6fdaccadabebf73c0b7d29de4c0ed459a506e36c3039310ace45f598"
    )
