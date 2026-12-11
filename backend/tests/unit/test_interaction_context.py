from dataclasses import replace
from typing import Final
from uuid import uuid4

from pydantic import JsonValue, TypeAdapter

from backend.test_helpers.data_flows import alias
from backend.test_helpers.interaction_wire import restored_table, restored_text
from backend.test_helpers.interactions import interaction_record
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.prompts.design_prompt import design_messages
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    RuleException,
    SourcePin,
)

JSON_OBJECT: Final[TypeAdapter[dict[str, JsonValue]]] = TypeAdapter(dict[str, JsonValue])
REPEATED_TEXT: Final[str] = "Repeat this condition.\nRepeat this condition."
RULE_TEXT: Final[str] = "Require verified transport.\nRequire verified transport."
EXCEPTION_TEXT: Final[str] = "Permit the documented legacy receiver."
EXCEPTION_BASIS: Final[str] = "Approval record seven."
SOURCE_TEXT: Final[str] = f"{REPEATED_TEXT}\n{RULE_TEXT}\n{EXCEPTION_TEXT}\n{EXCEPTION_BASIS}"


def context_fixture() -> DesignContext:
    _, base, original, _ = interaction_record()
    first: SourcePin = next(pin for pin in base.model.sources if isinstance(pin, SourcePin))
    source: SourcePin = replace(first, quote=SOURCE_TEXT)
    second: SourcePin = replace(first, id=uuid4(), quote="Obtain owner approval.")
    exception: RuleException = RuleException(
        uuid4(), (base.model.objects[1].id,), EXCEPTION_BASIS, EXCEPTION_TEXT
    )
    rule: ArchitectureRule = ArchitectureRule(
        uuid4(),
        3,
        "RULE-A",
        RULE_TEXT,
        RULE_TEXT,
        True,
        exceptions=(exception,),
        evidence=(source,),
    )
    other: ArchitectureRule = ArchitectureRule(
        uuid4(),
        2,
        "RULE-B",
        "Obtain owner approval.",
        "Corporate owner rule.",
        True,
        evidence=(second,),
    )
    model: ArchitectureModel = replace(
        base.model,
        requirements=(
            replace(
                base.model.requirements[0],
                original_text=REPEATED_TEXT,
                normalized_text=REPEATED_TEXT,
                evidence=(source,),
            ),
        ),
        sources=(source, second),
        rules=(rule, other),
    )
    return build_context(
        model,
        original.requirement_ref,
        original.view_id,
        "Review the supplied transport and exception facts.",
        design_scope="interactions",
    )


def test_actual_wire_preserves_repeated_prose_all_rules_exception_scope_and_source_identity() -> (
    None
):
    context: DesignContext = context_fixture()
    payload: dict[str, JsonValue] = JSON_OBJECT.validate_json(design_messages(context)[-1].content)
    aliases: JsonValue = payload["aliases"]
    assert isinstance(aliases, dict)
    expected: dict[str, str] = {alias(context, context.requirement_ref.id): REPEATED_TEXT}
    for source in context.model.sources:
        assert isinstance(source, SourcePin)
        expected[
            next(
                item.alias
                for item in context.aliases
                if item.ref.id == source.id and item.ref.kind == "source"
            )
        ] = source.quote or ""
    for rule in context.model.rules:
        expected[alias(context, rule.id)] = "\n".join(
            dict.fromkeys((rule.text, rule.summary, *(item.text for item in rule.exceptions)))
        )
    assert {key: restored_text(aliases, key) for key in expected} == expected
    assert (
        restored_text(aliases, alias(context, context.requirement_ref.id)).count(
            "Repeat this condition."
        )
        == 2
    )
    model: JsonValue = payload["model"]
    assert isinstance(model, dict)
    rules: list[dict[str, JsonValue]] = restored_table(model["rules"])
    assert len(rules) == 2
    first: dict[str, JsonValue] = next(item for item in rules if item["code"] == "RULE-A")
    original_rule: ArchitectureRule = next(
        item for item in context.model.rules if item.code == "RULE-A"
    )
    assert first["revision"] == 3
    assert first["mandatory"] is True
    assert first["exceptions"] == [
        {
            "id": str(original_rule.exceptions[0].id),
            "scope_ids": [alias(context, context.model.objects[1].id)],
            "basis": EXCEPTION_BASIS,
            "text": EXCEPTION_TEXT,
        }
    ]
    assert len(restored_table(model["sources"])) == 2
    sources: list[dict[str, JsonValue]] = restored_table(model["sources"])
    assert {item["evidence_status"] for item in sources} == {"verified"}
    documents: JsonValue = model["documents"]
    locations: JsonValue = model["locations"]
    assert isinstance(documents, list)
    assert isinstance(locations, list)
    assert documents == [
        {
            "ref": "P1",
            "document_id": str(context.model.sources[0].document_id),
            "version_id": str(context.model.sources[0].version_id),
            "sha256": context.model.sources[0].sha256,
        }
    ]
    assert locations[0] == {
        "ref": "LOC1",
        "document_ref": "P1",
        "locator": {"kind": "lines", "start": 1, "end": 1, "section": "", "path": ""},
    }
    pinned: SourcePin = next(item for item in context.model.sources if isinstance(item, SourcePin))
    assert str(pinned.fragment_id) in context.manifest_json
