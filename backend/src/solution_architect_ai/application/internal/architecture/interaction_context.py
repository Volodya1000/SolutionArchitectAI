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
from solution_architect_ai.domain.architecture.common import Provenance, SubjectKind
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
        item.id: technical_basis(item.provenance) for item in records
    }
    object_kinds: dict[UUID, str] = {item.id: f"kind: {item.kind.value}" for item in model.objects}
    return tuple(
        compact_alias_fact(alias, requirements, rules, technical, object_kinds) for alias in aliases
    )


def technical_basis(provenance: Provenance) -> set[str]:
    if provenance.kind != "ai" or provenance.author != "architecture-design":
        return set()
    return {fact for fact in provenance.basis if fact.startswith("context:") and len(fact) == 72}


def compact_alias_fact(
    alias: DesignAlias,
    requirements: dict[UUID, Requirement],
    rules: dict[UUID, ArchitectureRule],
    technical: dict[UUID, set[str]],
    object_kinds: dict[UUID, str],
) -> DesignAlias:
    text: str = alias_fact_text(alias, requirements, rules)
    excluded: set[str] = technical.get(alias.ref.id, set())
    return replace(
        alias,
        text="\n".join(
            line
            for line in text.split("\n")
            if line not in excluded and line != object_kinds.get(alias.ref.id)
        ),
    )


def alias_fact_text(
    alias: DesignAlias, requirements: dict[UUID, Requirement], rules: dict[UUID, ArchitectureRule]
) -> str:
    if alias.ref.kind == SubjectKind.REQUIREMENT and alias.ref.id in requirements:
        requirement: Requirement = requirements[alias.ref.id]
        return "\n".join(dict.fromkeys((requirement.original_text, requirement.normalized_text)))
    if alias.ref.kind == SubjectKind.RULE and alias.ref.id in rules:
        rule: ArchitectureRule = rules[alias.ref.id]
        return "\n".join(
            dict.fromkeys((rule.text, rule.summary, *(item.text for item in rule.exceptions)))
        )
    return alias.text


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
    kind: JsonValue = ref.get("kind") if isinstance(ref, dict) else None
    if kind == "source":
        result.pop("source_ids", None)
        return result
    source_ids: JsonValue = value.get("source_ids")
    if isinstance(source_ids, list):
        result["source_ids"] = [
            identities.get(item, item) if isinstance(item, str) else item for item in source_ids
        ]
    reference: dict[str, JsonValue] | None = referenced_alias_text(value, sources)
    if reference is not None:
        result.pop("text", None)
        result.update(reference)
    if kind in {"requirement", "rule"}:
        result.pop("source_ids", None)
    return result


def referenced_alias_text(
    value: dict[str, JsonValue], sources: dict[str, DesignAlias]
) -> dict[str, JsonValue] | None:
    source_ids: JsonValue = value.get("source_ids")
    text: JsonValue = value.get("text")
    if not isinstance(source_ids, list) or not isinstance(text, str):
        return None
    for identifier in source_ids:
        source: DesignAlias | None = (
            sources.get(identifier) if isinstance(identifier, str) else None
        )
        reference: dict[str, JsonValue] | None = source_text_reference(text, source)
        if reference is not None:
            return reference
    return None


def source_text_reference(text: str, source: DesignAlias | None) -> dict[str, JsonValue] | None:
    if source is None:
        return None
    if text and text in source.text:
        return {
            "text_source": {
                "ref": source.alias,
                "start": source.text.index(text),
                "end": source.text.index(text) + len(text),
            }
        }
    if source.text and source.text in text:
        return {"text_parts": source_text_parts(text, source)}
    return None


def source_text_parts(text: str, source: DesignAlias) -> list[JsonValue]:
    before: str
    after: str
    before, after = text.split(source.text, 1)
    parts: list[JsonValue] = []
    if before:
        parts.append({"text": before})
    parts.append({"full_source": source.alias})
    if after:
        parts.append({"text": after})
    return parts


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
        if isinstance(source, dict):
            compact_source_identity(source, identities, documents, location_ids, locations)
    model["documents"] = documents
    model["locations"] = locations


def compact_source_identity(
    source: dict[str, JsonValue],
    identities: dict[str, str],
    documents: list[JsonValue],
    location_ids: dict[str, str],
    locations: list[JsonValue],
) -> None:
    document: dict[str, JsonValue] = {
        key: source[key] for key in ("document_id", "version_id", "sha256") if key in source
    }
    document_ref: str = grouped_reference(document, identities, documents, "P")
    for key in document:
        source.pop(key)
    location: dict[str, JsonValue] = {
        "document_ref": document_ref,
        "locator": source.get("locator"),
    }
    source["location_ref"] = grouped_reference(location, location_ids, locations, "LOC")
    source.pop("fragment_id", None)
    source.pop("locator", None)


def grouped_reference(
    value: dict[str, JsonValue], identities: dict[str, str], records: list[JsonValue], prefix: str
) -> str:
    identity: str = canonical_json(value)
    if identity not in identities:
        reference: str = f"{prefix}{len(identities) + 1}"
        identities[identity] = reference
        records.append({"ref": reference, **value})
    return identities[identity]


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
    records: dict[str, str] = model_records(model_payload(model))
    compact_changes: list[JsonValue] = []
    for change in changes:
        if isinstance(change, dict):
            compacted: dict[str, JsonValue] | None = prompt_change(change, identities, records)
            if compacted is not None:
                compact_changes.append(compacted)
    previous["changes"] = compact_changes


def prompt_change(
    change: dict[str, JsonValue], identities: dict[str, str], records: dict[str, str]
) -> dict[str, JsonValue] | None:
    decode_history_fields(change, identities)
    path: JsonValue = change.get("path")
    before: JsonValue = change.get("before")
    after: JsonValue = change.get("after")
    if before == after:
        return None
    change["before"], change["after"] = changed_history_values(before, after)
    if isinstance(path, str):
        current_alias: str | None = matching_history_alias(path, after, identities, records)
        if current_alias is not None:
            change["after"] = {"current_alias": current_alias}
        change["path"] = history_alias_path(path, identities)
    return change


def history_alias_path(path: str, identities: dict[str, str]) -> str:
    for identifier, alias in identities.items():
        path = path.replace(identifier, alias)
    return path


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
