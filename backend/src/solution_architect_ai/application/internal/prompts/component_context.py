"""Render a citation index, without changing the reviewed snapshot or its digest."""

import json
from uuid import UUID

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.design.component_facts import (
    responsibility_facts,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import ArchitectureObject, ObjectKind
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.requirements import RequirementCategory


def _current_requirement_aliases(context: DesignContext) -> dict[tuple[UUID, int], str]:
    return {
        (entry.ref.id, entry.ref.revision): entry.alias
        for entry in context.aliases
        if entry.ref.kind == SubjectKind.REQUIREMENT and entry.analysis_ref is None
    }


def _citation_text(record: Requirement) -> str:
    if len(record.normalized_text) <= 2000 < len(record.original_text):
        return record.normalized_text
    return record.original_text


def _is_condition(record: Requirement, text: str) -> bool:
    return len(text) <= 2000 and record.category in {
        RequirementCategory.CONSTRAINT,
        RequirementCategory.NON_FUNCTIONAL,
    }


def _requirement_quotes(context: DesignContext) -> dict[str, JsonValue]:
    aliases: dict[tuple[UUID, int], str] = _current_requirement_aliases(context)
    conditions: list[JsonValue] = []
    choices: dict[str, JsonValue] = {"conditions": conditions}
    selected: tuple[UUID, int] = (context.requirement_ref.id, context.requirement_ref.revision)
    record: Requirement
    for record in context.model.requirements:
        key: tuple[UUID, int] = (record.id, record.revision)
        alias: str | None = aliases.get(key)
        if alias is None:
            continue
        text: str = _citation_text(record)
        pair: dict[str, JsonValue] = {"ref": alias, "quote": text[:2000]}
        if key == selected:
            choices["selected"] = pair
        elif _is_condition(record, text):
            conditions.append(pair)
    return choices


def citation_choices(context: DesignContext) -> dict[str, JsonValue]:
    components: dict[UUID, ArchitectureObject] = {
        item.id: item for item in context.model.objects if item.kind == ObjectKind.COMPONENT
    }
    candidates: list[JsonValue] = []
    choices: dict[str, JsonValue] = _requirement_quotes(context)
    choices["components"] = candidates
    entry: DesignAlias
    for entry in context.aliases:
        if entry.ref.kind == SubjectKind.OBJECT and entry.ref.id in components:
            item: ArchitectureObject = components[entry.ref.id]
            facts: list[JsonValue] = [
                {"ref": entry.alias, "quote": value[:240]}
                for value in dict.fromkeys(responsibility_facts(item))
                if value.strip() and value in entry.text
            ]
            candidates.append(
                {"name": item.name, "existing_ref": entry.alias, "responsibilities": facts[:3]}
            )
    return choices


def _compact_pins(entry: dict[str, JsonValue], catalog: dict[str, JsonValue]) -> None:
    pins: JsonValue = entry.get("pins")
    if not isinstance(pins, list) or not pins or entry.get("source_ids"):
        return
    ids: list[JsonValue] = []
    pin: JsonValue
    for pin in pins:
        if not isinstance(pin, dict):
            return
        key: JsonValue = pin.get("id")
        if not isinstance(key, str) or catalog.get(key) != pin:
            return
        ids.append(key)
    entry["pins"] = []
    entry["source_ids"] = ids


def compact_alias_pins(manifest: dict[str, JsonValue]) -> None:
    """Only collapse exact duplicate pins present in the complete source catalog."""
    model: JsonValue = manifest.get("model")
    aliases: JsonValue = manifest.get("aliases")
    if not isinstance(model, dict) or not isinstance(aliases, list):
        return
    sources: JsonValue = model.get("sources")
    if not isinstance(sources, list):
        return
    catalog: dict[str, JsonValue] = {
        key: row
        for row in sources
        if isinstance(row, dict) and isinstance(key := row.get("id"), str)
    }
    entry: JsonValue
    for entry in aliases:
        if isinstance(entry, dict):
            _compact_pins(entry, catalog)


def component_prompt(context: DesignContext, manifest: JsonValue) -> str:
    if (
        context.discussion is None
        or context.design_scope != "component_responsibility"
        or not isinstance(manifest, dict)
    ):
        return context.manifest_json
    compact_alias_pins(manifest)
    manifest["citation_choices"] = citation_choices(context)
    return json.dumps(manifest, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
