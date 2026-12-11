"""Compact call context: exact facts in aliases, topology and source identities once.

The full model remains the immutable server-side acceptance base. This projection
omits repeated text, layout and derived status, never source/subject identity or
scope. Source alias quotations are the sole quoted source text on the wire.
"""

from dataclasses import replace
from uuid import UUID

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.data_context import data_model_input
from solution_architect_ai.application.internal.architecture.design_serialization import (
    JSON_ADAPTER,
    canonical_json,
    model_payload,
    model_records,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    Relationship,
)
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement


def interaction_model_input(
    model: ArchitectureModel, aliases: tuple[DesignAlias, ...]
) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = data_model_input(model)
    for collection in ("objects", "relationships", "requirements", "rules", "decisions"):
        records: JsonValue = payload.get(collection)
        if isinstance(records, list):
            payload[collection] = [compact_record(item) for item in records]
    sources: JsonValue = payload.get("sources")
    if isinstance(sources, list):
        payload["sources"] = [source_identity(item) for item in sources]
    views: JsonValue = payload.get("views")
    if isinstance(views, list):
        payload["views"] = [compact_views(item) for item in views]
    identities: dict[str, str] = {
        str(alias.ref.id): alias.alias for alias in aliases if alias.analysis_ref is None
    }
    compacted: JsonValue = compact_values(payload, identities)
    if not isinstance(compacted, dict):
        raise ValueError("An interaction context must remain an object")
    return compacted


def source_identity(value: JsonValue) -> JsonValue:
    if not isinstance(value, dict):
        return value
    return {
        key: item
        for key, item in value.items()
        if key
        in {
            "id",
            "document_id",
            "version_id",
            "sha256",
            "fragment_id",
            "locator",
            "evidence_status",
            "evidence_reason",
        }
    }


def compact_record(value: JsonValue) -> JsonValue:
    if not isinstance(value, dict):
        return value
    # Aliases retain exact names, responsibility facts and human text. Relations
    # retain transport attributes because their aliases describe provenance only.
    result: dict[str, JsonValue] = {
        key: item
        for key, item in value.items()
        if key
        not in {
            "provenance",
            "evidence",
            "original_text",
            "normalized_text",
            "text",
            "summary",
            "proposal",
            "alternative",
            "migration_note",
            "coverage",
        }
    }
    if "kind" in value and "source_id" not in value:
        result.pop("attributes", None)
    result.pop("name", None)
    evidence: JsonValue = value.get("evidence")
    if isinstance(evidence, list):
        result["source_ids"] = [
            item["id"] for item in evidence if isinstance(item, dict) and "id" in item
        ]
    return result


def compact_views(value: JsonValue) -> JsonValue:
    if not isinstance(value, dict):
        return value
    nodes: JsonValue = value.get("nodes")
    edges: JsonValue = value.get("edges")
    return {
        "id": value.get("id"),
        "name": value.get("name"),
        "viewpoint": value.get("viewpoint"),
        "object_ids": [
            item["object_id"] for item in nodes if isinstance(item, dict) and "object_id" in item
        ]
        if isinstance(nodes, list)
        else [],
        "relationship_ids": [
            item["relationship_id"]
            for item in edges
            if isinstance(item, dict) and "relationship_id" in item
        ]
        if isinstance(edges, list)
        else [],
        "references": value.get("references", []),
    }


def compact_values(
    value: JsonValue, identities: dict[str, str], *, identity_field: bool = False
) -> JsonValue:
    if isinstance(value, dict):
        return {
            key: compact_values(
                item, identities, identity_field=key == "id" or key.endswith(("_id", "_ids"))
            )
            for key, item in value.items()
            if item is not None and item != [] and item != {}
        }
    if isinstance(value, list):
        return [compact_values(item, identities, identity_field=identity_field) for item in value]
    return identities.get(value, value) if identity_field and isinstance(value, str) else value


def interaction_aliases(
    model: ArchitectureModel, aliases: tuple[DesignAlias, ...]
) -> tuple[DesignAlias, ...]:
    """Deduplicate whole equivalent fields; never remove repeated source lines."""
    requirements: dict[UUID, Requirement] = {item.id: item for item in model.requirements}
    rules: dict[UUID, ArchitectureRule] = {item.id: item for item in model.rules}
    records: tuple[ArchitectureObject | Relationship | Decision, ...] = (
        *model.objects,
        *model.relationships,
        *model.decisions,
    )
    technical: dict[UUID, set[str]] = {
        item.id: {
            fact
            for fact in item.provenance.basis
            if fact.startswith("context:") and len(fact) == 72
        }
        for item in records
        if item.provenance.kind == "ai" and item.provenance.author == "architecture-design"
    }
    object_kinds: dict[UUID, str] = {item.id: f"kind: {item.kind.value}" for item in model.objects}
    result: list[DesignAlias] = []
    for alias in aliases:
        texts: tuple[str, ...] = (alias.text,)
        if alias.ref.kind == SubjectKind.REQUIREMENT and alias.ref.id in requirements:
            requirement: Requirement = requirements[alias.ref.id]
            texts = (requirement.original_text, requirement.normalized_text)
        elif alias.ref.kind == SubjectKind.RULE and alias.ref.id in rules:
            rule: ArchitectureRule = rules[alias.ref.id]
            texts = (rule.text, rule.summary, *(item.text for item in rule.exceptions))
        text: str = "\n".join(dict.fromkeys(texts))
        if alias.ref.id in object_kinds:
            text = "\n".join(
                line for line in text.split("\n") if line != object_kinds[alias.ref.id]
            )
        if alias.ref.id in technical:
            text = "\n".join(
                line for line in text.split("\n") if line not in technical[alias.ref.id]
            )
        result.append(replace(alias, text=text))
    return tuple(result)


def interaction_prompt(context: DesignContext) -> str:
    payload: JsonValue = JSON_ADAPTER.validate_json(context.manifest_json)
    if not isinstance(payload, dict):
        raise ValueError("An interaction prompt must remain an object")
    aliases: JsonValue = payload.get("aliases")
    identity: dict[str, str] = {
        str(alias.ref.id): alias.alias for alias in context.aliases if alias.analysis_ref is None
    }
    sources: dict[str, DesignAlias] = {
        str(alias.ref.id): alias
        for alias in context.aliases
        if alias.ref.kind == SubjectKind.SOURCE
    }
    if isinstance(aliases, list):
        payload["aliases"] = {
            str(alias["alias"]): prompt_alias(alias, identity, sources)
            for alias in aliases
            if isinstance(alias, dict) and "alias" in alias
        }
    payload["requirement_ref"] = identity[str(context.requirement_ref.id)]
    payload["view_id"] = identity[str(context.view_id)]
    if context.interaction_subject_id is not None:
        payload["interaction_subject_id"] = identity[str(context.interaction_subject_id)]
    payload.pop("coverage", None)
    payload.pop("context_version", None)
    payload.pop("design_scope", None)
    prompt_sources(payload)
    prompt_tables(payload)
    prompt_history(payload, identity, context.model)
    return canonical_json(payload)


def prompt_alias(
    value: dict[str, JsonValue], identities: dict[str, str], sources: dict[str, DesignAlias]
) -> JsonValue:
    result: dict[str, JsonValue] = {
        key: item for key, item in value.items() if key not in {"ref", "alias"}
    }
    ref: JsonValue = value.get("ref")
    if isinstance(ref, dict) and ref.get("kind") == "source":
        result.pop("source_ids", None)
        return result
    source_ids: JsonValue = value.get("source_ids")
    text: JsonValue = value.get("text")
    if isinstance(source_ids, list):
        result["source_ids"] = [
            identities.get(item, item) if isinstance(item, str) else item for item in source_ids
        ]
        if isinstance(text, str):
            for identifier in source_ids:
                source: DesignAlias | None = (
                    sources.get(identifier) if isinstance(identifier, str) else None
                )
                if source is not None and text and text in source.text:
                    result.pop("text", None)
                    result["text_source"] = {
                        "ref": source.alias,
                        "start": source.text.index(text),
                        "end": source.text.index(text) + len(text),
                    }
                    break
                if source is not None and source.text and source.text in text:
                    before: str
                    after: str
                    before, after = text.split(source.text, 1)
                    parts: list[JsonValue] = []
                    if before:
                        parts.append({"text": before})
                    parts.append({"full_source": source.alias})
                    if after:
                        parts.append({"text": after})
                    result.pop("text", None)
                    result["text_parts"] = parts
                    break
    if isinstance(ref, dict) and ref.get("kind") in {"requirement", "rule"}:
        result.pop("source_ids", None)
    return result


def prompt_sources(payload: dict[str, JsonValue]) -> None:
    model: JsonValue = payload.get("model")
    if not isinstance(model, dict):
        return
    sources: JsonValue = model.get("sources")
    if not isinstance(sources, list):
        return
    identities: dict[str, str] = {}
    documents: list[JsonValue] = []
    location_ids: dict[str, str] = {}
    locations: list[JsonValue] = []
    for source in sources:
        if not isinstance(source, dict):
            continue
        document: dict[str, JsonValue] = {
            key: source[key] for key in ("document_id", "version_id", "sha256") if key in source
        }
        identity: str = canonical_json(document)
        if identity not in identities:
            reference: str = f"P{len(identities) + 1}"
            identities[identity] = reference
            documents.append({"ref": reference, **document})
        for key in document:
            source.pop(key)
        location: dict[str, JsonValue] = {
            "document_ref": identities[identity],
            "locator": source.get("locator"),
        }
        location_key: str = canonical_json(location)
        if location_key not in location_ids:
            location_ref: str = f"LOC{len(location_ids) + 1}"
            location_ids[location_key] = location_ref
            locations.append({"ref": location_ref, **location})
        source["location_ref"] = location_ids[location_key]
        source.pop("fragment_id", None)
        source.pop("locator", None)
    model["documents"] = documents
    model["locations"] = locations


def prompt_tables(payload: dict[str, JsonValue]) -> None:
    model: JsonValue = payload.get("model")
    if not isinstance(model, dict):
        return
    for collection in ("objects", "relationships", "rules", "sources"):
        records: JsonValue = model.get(collection)
        if (
            not isinstance(records, list)
            or not records
            or not all(isinstance(item, dict) for item in records)
        ):
            continue
        dictionaries: list[dict[str, JsonValue]] = [
            item for item in records if isinstance(item, dict)
        ]
        columns: list[str] = sorted({key for item in dictionaries for key in item})
        column_values: list[JsonValue] = list(columns)
        model[collection] = {
            "columns": column_values,
            "rows": [[item.get(key) for key in columns] for item in dictionaries],
        }


def prompt_history(
    payload: dict[str, JsonValue], identities: dict[str, str], model: ArchitectureModel
) -> None:
    previous: JsonValue = payload.get("previous_proposal")
    if not isinstance(previous, dict):
        return
    changes: JsonValue = previous.get("changes")
    if not isinstance(changes, list):
        return
    current_records: dict[str, str] = model_records(model_payload(model))
    compact_changes: list[JsonValue] = []
    for change in changes:
        if not isinstance(change, dict):
            continue
        decode_history_fields(change, identities)
        path: JsonValue = change.get("path")
        before: JsonValue = change.get("before")
        after: JsonValue = change.get("after")
        if before == after:
            continue
        change["before"], change["after"] = changed_history_values(before, after)
        if isinstance(path, str):
            current_alias: str | None = matching_history_alias(
                path, after, identities, current_records
            )
            if current_alias is not None:
                change["after"] = {"current_alias": current_alias}
            for identifier, alias in identities.items():
                path = path.replace(identifier, alias)
            change["path"] = path
        compact_changes.append(change)
    previous["changes"] = compact_changes


def changed_history_values(before: JsonValue, after: JsonValue) -> tuple[JsonValue, JsonValue]:
    if not isinstance(before, dict) or not isinstance(after, dict):
        return before, after
    old: dict[str, JsonValue] = {}
    new: dict[str, JsonValue] = {}
    for key in before.keys() | after.keys():
        if before.get(key) != after.get(key):
            old[key], new[key] = changed_history_values(before.get(key), after.get(key))
    return old, new


def matching_history_alias(
    path: str, after: JsonValue, identities: dict[str, str], records: dict[str, str]
) -> str | None:
    current_text: str | None = records.get(path)
    if current_text is None or not isinstance(after, dict):
        return None
    current: JsonValue = JSON_ADAPTER.validate_json(current_text)
    if not isinstance(current, dict):
        return None
    fields: dict[str, JsonValue] = {key: current[key] for key in after if key in current}
    if history_attribute_order(compact_values(fields, identities)) != history_attribute_order(
        after
    ):
        return None
    identifier: str = path.split("/")[-1].removesuffix(".json")
    return identities.get(identifier)


def history_attribute_order(value: JsonValue) -> JsonValue:
    if not isinstance(value, dict):
        return value
    result: dict[str, JsonValue] = dict(value)
    attributes: JsonValue = result.get("attributes")
    if isinstance(attributes, list):
        result["attributes"] = sorted(attributes, key=canonical_json)
    return result


def decode_history_fields(change: dict[str, JsonValue], identities: dict[str, str]) -> None:
    for field in ("before", "after"):
        value: JsonValue = change.get(field)
        if isinstance(value, str):
            change[field] = compact_values(JSON_ADAPTER.validate_json(value), identities)
