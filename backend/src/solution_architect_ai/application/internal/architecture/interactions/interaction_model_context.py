from dataclasses import replace
from uuid import UUID

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.data.data_context import (
    data_model_input,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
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
            payload[collection] = [_compact_record(item) for item in records]
    sources: JsonValue = payload.get("sources")
    if isinstance(sources, list):
        payload["sources"] = [_source_identity(item) for item in sources]
    views: JsonValue = payload.get("views")
    if isinstance(views, list):
        payload["views"] = [_compact_views(item) for item in views]
    identities: dict[str, str] = {
        str(alias.ref.id): alias.alias for alias in aliases if alias.analysis_ref is None
    }
    compacted: JsonValue = compact_values(payload, identities)
    if not isinstance(compacted, dict):
        raise ValueError("An interaction context must remain an object")
    return compacted


def _source_identity(value: JsonValue) -> JsonValue:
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


def _compact_record(value: JsonValue) -> JsonValue:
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


def _compact_views(value: JsonValue) -> JsonValue:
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
        item.id: _technical_basis(item.provenance) for item in records
    }
    object_kinds: dict[UUID, str] = {item.id: f"kind: {item.kind.value}" for item in model.objects}
    return tuple(
        _compact_alias_fact(alias, requirements, rules, technical, object_kinds)
        for alias in aliases
    )


def _technical_basis(provenance: Provenance) -> set[str]:
    if provenance.kind != "ai" or provenance.author != "architecture-design":
        return set()
    return {fact for fact in provenance.basis if fact.startswith("context:") and len(fact) == 72}


def _compact_alias_fact(
    alias: DesignAlias,
    requirements: dict[UUID, Requirement],
    rules: dict[UUID, ArchitectureRule],
    technical: dict[UUID, set[str]],
    object_kinds: dict[UUID, str],
) -> DesignAlias:
    text: str = _alias_fact_text(alias, requirements, rules)
    excluded: set[str] = technical.get(alias.ref.id, set())
    return replace(
        alias,
        text="\n".join(
            line
            for line in text.split("\n")
            if line not in excluded and line != object_kinds.get(alias.ref.id)
        ),
    )


def _alias_fact_text(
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
