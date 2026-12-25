from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.interactions.interaction_model_context import (
    compact_values,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    JSON_ADAPTER,
    canonical_json,
    model_payload,
    model_records,
)
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
)


def prompt_history(
    payload: dict[str, JsonValue], identities: dict[str, str], model: ArchitectureModel
) -> dict[str, JsonValue]:
    previous: JsonValue = payload.get("previous_proposal")
    if not isinstance(previous, dict):
        return payload
    changes: JsonValue = previous.get("changes")
    if not isinstance(changes, list):
        return payload
    records: dict[str, str] = model_records(model_payload(model))
    compact_changes: list[JsonValue] = []
    change: JsonValue
    for change in changes:
        if isinstance(change, dict):
            compacted: dict[str, JsonValue] | None = prompt_change(change, identities, records)
            if compacted is not None:
                compact_changes.append(compacted)
    return {**payload, "previous_proposal": {**previous, "changes": compact_changes}}


def prompt_change(
    change: dict[str, JsonValue], identities: dict[str, str], records: dict[str, str]
) -> dict[str, JsonValue] | None:
    change = _decode_history_fields(change, identities)
    path: JsonValue = change.get("path")
    before: JsonValue = change.get("before")
    after: JsonValue = change.get("after")
    if before == after:
        return None
    change["before"], change["after"] = _changed_history_values(before, after)
    if isinstance(path, str):
        current_alias: str | None = _matching_history_alias(path, after, identities, records)
        if current_alias is not None:
            change["after"] = {"current_alias": current_alias}
        change["path"] = _history_alias_path(path, identities)
    return change


def _history_alias_path(path: str, identities: dict[str, str]) -> str:
    identifier: str
    alias: str
    for identifier, alias in identities.items():
        path = path.replace(identifier, alias)
    return path


def _changed_history_values(before: JsonValue, after: JsonValue) -> tuple[JsonValue, JsonValue]:
    if not isinstance(before, dict) or not isinstance(after, dict):
        return before, after
    old: dict[str, JsonValue] = {}
    new: dict[str, JsonValue] = {}
    key: str
    for key in before.keys() | after.keys():
        if before.get(key) != after.get(key):
            old[key], new[key] = _changed_history_values(before.get(key), after.get(key))
    return old, new


def _matching_history_alias(
    path: str, after: JsonValue, identities: dict[str, str], records: dict[str, str]
) -> str | None:
    current_text: str | None = records.get(path)
    if current_text is None or not isinstance(after, dict):
        return None
    current: JsonValue = JSON_ADAPTER.validate_json(current_text)
    if not isinstance(current, dict):
        return None
    fields: dict[str, JsonValue] = {key: current[key] for key in after if key in current}
    if _history_attribute_order(compact_values(fields, identities)) != _history_attribute_order(
        after
    ):
        return None
    identifier: str = path.rsplit("/", maxsplit=1)[-1].removesuffix(".json")
    return identities.get(identifier)


def _history_attribute_order(value: JsonValue) -> JsonValue:
    if not isinstance(value, dict):
        return value
    result: dict[str, JsonValue] = dict(value)
    attributes: JsonValue = result.get("attributes")
    if isinstance(attributes, list):
        result["attributes"] = sorted(attributes, key=canonical_json)
    return result


def _decode_history_fields(
    change: dict[str, JsonValue], identities: dict[str, str]
) -> dict[str, JsonValue]:
    change = dict(change)
    field: str
    for field in ("before", "after"):
        value: JsonValue = change.get(field)
        if isinstance(value, str):
            change[field] = compact_values(JSON_ADAPTER.validate_json(value), identities)
    return change
