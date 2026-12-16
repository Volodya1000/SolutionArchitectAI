from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.interactions.interaction_history_context import (
    prompt_history,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_source_context import (
    prompt_sources,
)
from solution_architect_ai.application.internal.architecture.interactions.interaction_table_context import (
    prompt_tables,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
    canonical_json,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.domain.architecture.common import SubjectKind


def interaction_prompt(context: DesignContext, manifest: JsonValue = None) -> str:
    payload: JsonValue = (
        JSON_ADAPTER.validate_json(context.manifest_json) if manifest is None else manifest
    )
    if not isinstance(payload, dict):
        raise ValueError("An interaction prompt must remain an object")
    payload = payload.copy()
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
            str(alias["alias"]): _prompt_alias(alias, identity, sources)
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
    payload = prompt_sources(payload)
    payload = prompt_tables(payload)
    payload = prompt_history(payload, identity, context.model)
    return canonical_json(payload)


def _prompt_alias(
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
    reference: dict[str, JsonValue] | None = _referenced_alias_text(value, sources)
    if reference is not None:
        result.pop("text", None)
        result.update(reference)
    if kind in {"requirement", "rule"}:
        result.pop("source_ids", None)
    return result


def _referenced_alias_text(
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
        reference: dict[str, JsonValue] | None = _source_text_reference(text, source)
        if reference is not None:
            return reference
    return None


def _source_text_reference(text: str, source: DesignAlias | None) -> dict[str, JsonValue] | None:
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
        return {"text_parts": _source_text_parts(text, source)}
    return None


def _source_text_parts(text: str, source: DesignAlias) -> list[JsonValue]:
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
