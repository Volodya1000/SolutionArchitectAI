import json
from pathlib import Path
from typing import Final

from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.persistence.architecture.codec import decode_model, encode_model

FIXTURE: Final[Path] = Path(__file__).parents[1] / "fixtures/pr4a/reporting-draft.json"


def test_legacy_requested_becomes_pending_without_rewriting_input() -> None:
    document: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    objects: object = document["objects"]
    assert isinstance(objects, list)
    objects[0]["approval"]["status"] = "requested"
    raw: str = json.dumps(document)
    decoded: DecodedModel = decode_model(raw)
    assert decoded.model is not None
    assert decoded.model.objects[0].approval.status == "pending"
    assert json.loads(raw)["objects"][0]["approval"]["status"] == "requested"
    assert '"schema_version": "1.1"' in encode_model(decoded.model)
    assert '"format_id": "saa-runtime"' in encode_model(decoded.model)
    assert decoded.model.requirements == ()
    assert decoded.model.checks == ()


def test_legacy_approved_and_confirmed_are_stale_without_verifiable_inputs() -> None:
    document: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    objects: object = document["objects"]
    assert isinstance(objects, list)
    objects[0]["approval"] = {"status": "approved", "note": "Original approval history"}
    objects[0]["quality"] = {"status": "confirmed", "basis": "Original manual basis"}
    decoded: DecodedModel = decode_model(json.dumps(document))
    assert decoded.model is not None
    assert decoded.model.objects[0].approval.status == "stale"
    assert decoded.model.objects[0].approval.note == "Original approval history"
    assert decoded.model.objects[0].quality.status == "needs_review"
    assert decoded.model.objects[0].quality.basis == "Original manual basis"
    assert decoded.model.decisions[0].status == "proposed"
    assert all(source.document_id == "reporting-system-brd" for source in decoded.model.sources)


def test_legacy_platform_attribute_becomes_typed_link() -> None:
    document: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    objects: object = document["objects"]
    assert isinstance(objects, list)
    platform_id: str = next(item["id"] for item in objects if item["kind"] == "platform")
    objects[0]["attributes"].append({"name": "platform_id", "value": platform_id})
    decoded: DecodedModel = decode_model(json.dumps(document))
    assert decoded.model is not None
    assert str(decoded.model.objects[0].platform_id) == platform_id


def test_legacy_conflicting_platform_attributes_are_diagnosed() -> None:
    document: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    objects: object = document["objects"]
    assert isinstance(objects, list)
    objects[0]["attributes"].extend(
        [
            {"name": "platform_id", "value": "10000000-0000-4000-8000-000000000001"},
            {"name": "platform_id", "value": "10000000-0000-4000-8000-000000000002"},
        ]
    )
    decoded: DecodedModel = decode_model(json.dumps(document))
    assert decoded.model is None
    assert decoded.validation.issues[0].code == "invalid_legacy_platform"
