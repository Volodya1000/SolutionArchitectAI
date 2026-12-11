"""Semantic data-design projection; the full immutable model remains the server base."""

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.design.design_serialization import (
    model_payload,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


def data_model_input(model: ArchitectureModel) -> dict[str, JsonValue]:
    payload: dict[str, JsonValue] = model_payload(model)
    analysis: JsonValue = payload.get("analysis")
    # Raw checks, layout and derived status cannot grant applicability or approval.
    for key in (
        "analysis",
        "checks",
        "check_report",
        "tree_order",
        "folders",
        "selected_object_ids",
    ):
        payload.pop(key, None)
    if isinstance(analysis, dict):
        payload["analysis"] = {
            key: analysis[key]
            for key in (
                "run_id",
                "cycle",
                "resume_version",
                "history_id",
                "questions",
                "question_history",
                "answers",
                "risks",
            )
            if key in analysis
        }
    collection: str
    for collection in ("objects", "relationships", "requirements", "rules", "decisions"):
        records: JsonValue = payload.get(collection)
        if isinstance(records, list):
            payload[collection] = [_semantic_record(item) for item in records]
    views: JsonValue = payload.get("views")
    if isinstance(views, list):
        payload["views"] = [_view_input(item) for item in views]
    return payload


def _semantic_record(value: JsonValue) -> JsonValue:
    if not isinstance(value, dict):
        return value
    return {key: item for key, item in value.items() if key not in {"quality", "approval"}}


def _view_input(value: JsonValue) -> JsonValue:
    if not isinstance(value, dict):
        return value
    result: dict[str, JsonValue] = {
        key: value[key] for key in ("id", "name", "viewpoint") if key in value
    }
    collection: str
    fields: tuple[str, ...]
    for collection, fields in (
        ("nodes", ("id", "object_id", "label_override")),
        (
            "edges",
            (
                "id",
                "relationship_id",
                "source_node_id",
                "target_node_id",
                "label_override",
                "access_mode",
            ),
        ),
        ("references", ("id", "target_view_id")),
        ("groups", ("id", "label", "node_ids", "object_id")),
    ):
        records: JsonValue = value.get(collection)
        result[collection] = (
            [
                {key: record[key] for key in fields if key in record}
                for record in records
                if isinstance(record, dict)
            ]
            if isinstance(records, list)
            else []
        )
    return result
