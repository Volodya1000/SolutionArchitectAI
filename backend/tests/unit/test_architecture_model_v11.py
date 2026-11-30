import json
from dataclasses import replace
from pathlib import Path
from typing import Final
from uuid import UUID

from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.domain.architecture.analysis import (
    AnalysisEvidence,
    AnalysisQuestion,
    AnalysisSnapshot,
)
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Relationship,
)
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator
from solution_architect_ai.persistence.architecture.canonical import canonical_model
from solution_architect_ai.persistence.architecture.codec import decode_model, encode_model

FIXTURE: Final[Path] = Path(__file__).parents[1] / "fixtures/pr4b/reference-mapping.json"
EXAMPLE: Final[Path] = Path(__file__).parents[3] / "docs/examples/reporting-system"


def reference_model() -> ArchitectureModel:
    fixture: dict[str, object] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    decoded: DecodedModel = decode_model(json.dumps(fixture["runtime_document"]))
    assert decoded.validation.valid, decoded.validation.issues
    assert decoded.model is not None
    return decoded.model


def test_complete_reference_mapping_round_trips_without_losing_records() -> None:
    model: ArchitectureModel = reference_model()
    assert (
        len(model.objects),
        len(model.relationships),
        len(model.requirements),
        len(model.rules),
        len(model.decisions),
        len(model.checks),
        len(model.sources),
        len(model.views),
    ) == (31, 26, 10, 11, 6, 10, 5, 2)
    assert {source.alias for source in model.sources if isinstance(source, SourcePin)} == {
        "RULES",
        "BRD",
        "SCOPE",
        "CAT",
        "DATA",
    }
    assert all(
        source.document_id == UUID("f4cc8e6a-5ac8-43e6-8553-92e955f16210")
        for source in model.sources
    )
    assert {item.code for item in model.requirements} == {
        "R-01",
        "R-02",
        "R-03",
        "R-04",
        "R-05",
        "R-06",
        "R-07",
        "N-01",
        "N-02",
        "N-03",
    }
    assert decode_model(encode_model(model)).model == canonical_model(model)
    assert all(check.method == "documentary_manual" for check in model.checks)
    assert set(model.check_report.check_ids) == {check.id for check in model.checks}
    assert model.scope is not None
    assert model.scope.name == "Система формирования отчётности"
    assert model.scope.context


def test_reference_preserves_properties_platform_and_renderer() -> None:
    model: ArchitectureModel = reference_model()
    documentary: dict[str, list[dict[str, object]]] = json.loads(
        (EXAMPLE / "objects.json").read_text(encoding="utf-8")
    )
    expected: dict[UUID, dict[str, object]] = {
        UUID(str(item["id"])): item for item in documentary["objects"]
    }
    for item in model.objects:
        record: dict[str, object] = expected[item.id]
        assert item.alias == record["alias"]
        assert (str(item.platform_id) if item.platform_id else None) == record.get("platform_id")
        properties: object = record["properties"]
        assert isinstance(properties, dict)
        assert {
            "название": item.name,
            **{
                attribute.name: list(attribute.value)
                if isinstance(attribute.value, tuple)
                else attribute.value
                for attribute in item.attributes
            },
        } == properties
    assert all(view.renderer.engine == "PlantUML" for view in model.views)
    assert all(view.renderer.layout == "automatic" for view in model.views)
    assert all(
        node.notation_type and node.renderer_alias and node.label_template
        for view in model.views
        for node in view.nodes
    )


def test_decision_status_is_independent_of_approval() -> None:
    model: ArchitectureModel = reference_model()
    document: dict[str, object] = json.loads(encode_model(model))
    decisions: object = document["decisions"]
    assert isinstance(decisions, list)
    decisions[0]["status"] = "accepted"
    decisions[0]["approval"]["status"] = "stale"
    restored: ArchitectureModel | None = decode_model(json.dumps(document)).model
    assert restored is not None
    assert restored.decisions[0].status == "accepted"
    assert restored.decisions[0].approval.status == "stale"


def test_quality_check_references_must_resolve() -> None:
    model: ArchitectureModel = reference_model()
    changed: ArchitectureModel = replace(
        model,
        objects=(
            replace(
                model.objects[0],
                quality=replace(model.objects[0].quality, check_ids=(UUID(int=999),)),
            ),
            *model.objects[1:],
        ),
    )
    decoded: DecodedModel = decode_model(encode_model(changed))
    assert any(
        issue.field == "quality.check_ids" and issue.code == "missing_reference"
        for issue in decoded.validation.issues
    )


def test_canonical_check_ids_and_frozen_analysis_sets_have_stable_bytes() -> None:

    model: ArchitectureModel = reference_model()
    snapshot: AnalysisSnapshot = AnalysisSnapshot(
        run_id=UUID(int=700),
        cycle=1,
        resume_version=2,
        digest="a" * 64,
        requirement_refs=tuple(
            EntityRevision(item.id, item.revision) for item in model.requirements
        ),
        source_check_ids=tuple(item.id for item in model.checks),
    )
    first: ArchitectureModel = replace(
        model,
        analysis=snapshot,
        objects=(
            replace(
                model.objects[0],
                quality=replace(
                    model.objects[0].quality, check_ids=tuple(item.id for item in model.checks)
                ),
            ),
            *model.objects[1:],
        ),
    )
    second: ArchitectureModel = replace(
        first,
        analysis=replace(
            snapshot,
            requirement_refs=tuple(reversed(snapshot.requirement_refs)),
            source_check_ids=tuple(reversed(snapshot.source_check_ids)),
        ),
        objects=(
            replace(
                first.objects[0],
                quality=replace(
                    first.objects[0].quality,
                    check_ids=tuple(reversed(first.objects[0].quality.check_ids)),
                ),
            ),
            *first.objects[1:],
        ),
    )
    assert encode_model(first) == encode_model(second)


def test_reference_requirements_rules_decisions_and_checks_preserve_independent_records() -> None:
    model: ArchitectureModel = reference_model()
    expected_requirements: dict[str, list[dict[str, object]]] = json.loads(
        (EXAMPLE / "requirements.json").read_text(encoding="utf-8")
    )
    requirements: dict[str | None, object] = {
        item.code: {
            "text": item.original_text,
            "normalized_text": item.normalized_text,
            "status": item.status,
            "source_ids": [str(pin.id) for pin in item.evidence],
        }
        for item in model.requirements
    }
    assert requirements == {
        str(item["id"]): {
            "text": item["text"],
            "normalized_text": item["text"],
            "status": item["status"],
            "source_ids": [item["source_id"]],
        }
        for item in expected_requirements["requirements"]
    }
    rules: dict[str | None, object] = {
        item.code: {
            "text": item.text,
            "summary": item.summary,
            "mandatory": item.mandatory,
            "exceptions": list(item.exceptions),
            "source_ids": [str(pin.id) for pin in item.evidence],
        }
        for item in model.rules
    }
    assert rules == {
        str(item["id"]): {
            "text": item["text"],
            "summary": item["summary"],
            "mandatory": item["mandatory"],
            "exceptions": item["exceptions"],
            "source_ids": [item["source_id"]],
        }
        for item in expected_requirements["rules"]
    }
    expected_decisions: dict[str, list[dict[str, object]]] = json.loads(
        (EXAMPLE / "decisions.json").read_text(encoding="utf-8")
    )
    assert {
        str(item.id): (item.proposal, item.alternative, item.status, item.provenance.author)
        for item in model.decisions
    } == {
        str(item["id"]): (item["proposal"], item["alternative"], item["status"], item["author"])
        for item in expected_decisions["decisions"]
    }
    expected_checks: dict[str, list[dict[str, object]]] = json.loads(
        (EXAMPLE / "checks.json").read_text(encoding="utf-8")
    )
    assert {
        str(item.id): (item.subject, item.basis, item.result, item.details, item.quality.basis)
        for item in model.checks
    } == {
        str(item["id"]): (
            item["subject"],
            item["basis"],
            item["result"],
            item["details"],
            quality_basis(item),
        )
        for item in expected_checks["checks"]
    }


def quality_basis(record: dict[str, object]) -> object:
    quality: object = record["quality"]
    assert isinstance(quality, dict)
    return quality["basis"]


def test_check_subject_can_reference_a_view_revision() -> None:

    model: ArchitectureModel = reference_model()
    changed: ArchitectureModel = replace(
        model,
        checks=(
            replace(
                model.checks[0], subject_refs=(SubjectRef(SubjectKind.VIEW, model.views[0].id),)
            ),
            *model.checks[1:],
        ),
    )
    decoded: DecodedModel = decode_model(encode_model(changed))
    assert decoded.validation.valid, decoded.validation.issues


def test_reference_decisions_have_explicit_typed_requirement_and_rule_mappings() -> None:
    model: ArchitectureModel = reference_model()
    requirement_codes: dict[UUID, str | None] = {item.id: item.code for item in model.requirements}
    rule_codes: dict[UUID, str | None] = {item.id: item.code for item in model.rules}
    assert {
        str(item.id): (
            {requirement_codes[ref.id] for ref in item.requirement_refs},
            {rule_codes[ref.id] for ref in item.rule_refs},
        )
        for item in model.decisions
    } == {
        "9e3191c9-2475-56c9-a507-6be9dc089c75": ({"R-01"}, {"ARCH-02"}),
        "dbe25058-3e70-578a-80e5-734b38e8aeba": ({"R-01", "R-02"}, {"ARCH-01"}),
        "801e8b7e-b53d-536d-b593-dc01fd98d744": ({"R-03", "R-06", "N-02"}, {"ARCH-01"}),
        "3e001607-3daf-5c38-bcf2-dd55a6cdbb37": ({"R-07", "N-03"}, {"SEC-04"}),
        "14689c6f-f449-5571-85ab-c4a23863fa1e": ({"N-03"}, {"SEC-02", "SEC-05"}),
        "f6252937-b9ed-5221-9756-21b9c4855b50": ({"N-02"}, {"SEC-06", "SEC-07", "SEC-08"}),
    }
    records: tuple[ArchitectureObject | Relationship, ...] = (*model.objects, *model.relationships)
    assert all(
        item.provenance.requirement_refs or item.provenance.rule_refs
        for item in records
        if any(basis in {"R-01", "SEC-01", "ARCH-01", "VIEW-01"} for basis in item.provenance.basis)
    )


def test_enriched_source_with_invalid_document_uuid_cannot_downgrade_to_legacy() -> None:
    document: dict[str, object] = json.loads(encode_model(reference_model()))
    sources: object = document["sources"]
    assert isinstance(sources, list)
    sources[0]["document_id"] = "invalid-document-alias"
    decoded: DecodedModel = decode_model(json.dumps(document))
    assert decoded.model is None
    assert any(
        issue.code == "invalid_shape" and "sources" in issue.field
        for issue in decoded.validation.issues
    )


def test_runtime_11_rejects_requested_approval_spelling() -> None:
    document: dict[str, object] = json.loads(encode_model(reference_model()))
    objects: object = document["objects"]
    assert isinstance(objects, list)
    objects[0]["approval"]["status"] = "requested"
    decoded: DecodedModel = decode_model(json.dumps(document))
    assert decoded.model is None
    assert any(
        issue.code == "invalid_shape" and "approval.status" in issue.field
        for issue in decoded.validation.issues
    )


def test_canonical_pins_include_locator_metadata_in_sort_order() -> None:

    model: ArchitectureModel = reference_model()
    pin: SourcePin = model.requirements[0].evidence[0]
    first_pin: SourcePin = replace(pin, locator=SourceLocator(LocatorKind.LINES, 1, 2))
    second_pin: SourcePin = replace(pin, locator=SourceLocator(LocatorKind.LINES, 3, 4))
    first: ArchitectureModel = replace(
        model,
        requirements=(
            replace(model.requirements[0], evidence=(first_pin, second_pin)),
            *model.requirements[1:],
        ),
    )
    second: ArchitectureModel = replace(
        first,
        requirements=(
            replace(first.requirements[0], evidence=(second_pin, first_pin)),
            *first.requirements[1:],
        ),
    )
    assert encode_model(first) == encode_model(second)


def test_canonical_analysis_question_evidence_is_an_unordered_set() -> None:

    model: ArchitectureModel = reference_model()
    first_evidence: AnalysisEvidence = AnalysisEvidence(
        None, None, None, "first", "First quote", "unverified", "unresolved"
    )
    second_evidence: AnalysisEvidence = replace(
        first_evidence, fragment_id="second", quote="Second quote"
    )
    question: AnalysisQuestion = AnalysisQuestion(
        UUID(int=700),
        "gap",
        1,
        "Question",
        "Basis",
        "Decision",
        True,
        (model.requirements[0].id,),
        (first_evidence, second_evidence),
    )
    snapshot: AnalysisSnapshot = AnalysisSnapshot(
        UUID(int=701),
        1,
        1,
        "a" * 64,
        (EntityRevision(model.requirements[0].id, 1),),
        questions=(question,),
    )
    first: ArchitectureModel = replace(model, analysis=snapshot)
    second: ArchitectureModel = replace(
        first,
        analysis=replace(
            snapshot, questions=(replace(question, sources=tuple(reversed(question.sources))),)
        ),
    )
    assert encode_model(first) == encode_model(second)


def test_source_pin_display_path_and_section_can_be_empty() -> None:
    model: ArchitectureModel = reference_model()
    source: SourcePin | object = model.sources[0]
    assert isinstance(source, SourcePin)
    changed: ArchitectureModel = replace(
        model, sources=(replace(source, path="", section=""), *model.sources[1:])
    )
    decoded: DecodedModel = decode_model(encode_model(changed))
    assert decoded.validation.valid, decoded.validation.issues
