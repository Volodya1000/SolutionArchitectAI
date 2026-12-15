import json
from hashlib import sha256
from typing import Final

from pydantic import JsonValue, TypeAdapter

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.task_models import TaskBinding
from solution_architect_ai.application.models.outbound.architecture_models import DraftRevision
from solution_architect_ai.application.models.outbound.publication_models import CommandKind
from solution_architect_ai.domain.architecture.model import ArchitectureModel

MODEL_ADAPTER: Final[TypeAdapter[ArchitectureModel]] = TypeAdapter(ArchitectureModel)
JSON_ADAPTER: Final[TypeAdapter[JsonValue]] = TypeAdapter(JsonValue)
COLLECTIONS: Final[tuple[str, ...]] = (
    "objects",
    "relationships",
    "sources",
    "requirements",
    "rules",
    "decisions",
    "checks",
    "folders",
    "views",
)


def canonical_json(value: JsonValue) -> str:
    return json.dumps(
        value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )


def canonical_payload[T](value: T, adapter: TypeAdapter[T]) -> str:
    return canonical_json(JSON_ADAPTER.validate_json(adapter.dump_json(value)))


def digest_text(value: str) -> str:
    return sha256(value.encode("utf-8")).hexdigest()


def model_payload(model: ArchitectureModel) -> dict[str, JsonValue]:
    payload: JsonValue = JSON_ADAPTER.validate_json(MODEL_ADAPTER.dump_json(model))
    payload = preserve_legacy_analysis_shape(payload)
    if not isinstance(payload, dict):
        raise ValueError("Architecture model must serialize to an object")
    collection: str
    for collection in COLLECTIONS:
        records: JsonValue = payload[collection]
        if isinstance(records, list):
            payload[collection] = sorted(records, key=_record_key)
    return payload


def preserve_legacy_analysis_shape(payload: JsonValue) -> JsonValue:
    """Absent B metadata must not invalidate already reviewed A model bytes/digests."""
    if not isinstance(payload, dict) or not isinstance(analysis := payload.get("analysis"), dict):
        return payload
    for collection, fields in (
        ("questions", ("parent_question_id",)),
        ("question_history", ("parent_question_id",)),
        ("answers", ("scope", "residual_question_id", "revision_audit")),
    ):
        omit_null_fields(analysis.get(collection), fields)
    return payload


def omit_null_fields(records: JsonValue, fields: tuple[str, ...]) -> None:
    if not isinstance(records, list):
        return
    for record in records:
        if not isinstance(record, dict):
            continue
        for field in fields:
            if record.get(field) is None:
                record.pop(field, None)


def _record_key(value: JsonValue) -> str:
    return str(value.get("id", "")) if isinstance(value, dict) else canonical_json(value)


def model_records(payload: dict[str, JsonValue]) -> dict[str, str]:
    """The same record boundaries as model files, without paths supplied by the model."""
    records: dict[str, str] = {}
    collection: str
    for collection in COLLECTIONS:
        values: JsonValue = payload[collection]
        if isinstance(values, list):
            value: JsonValue
            for value in values:
                records[f"{collection}/{_record_key(value)}.json"] = canonical_json(value)
    records["model.json"] = canonical_json(
        {key: value for key, value in payload.items() if key not in COLLECTIONS}
    )
    return records


def draft_digest(revision: DraftRevision) -> str:
    return sha256((revision.canonical_json or revision.raw_json).encode()).hexdigest()


def request_digest(
    actor: ActorContext, binding: TaskBinding, kind: CommandKind, command_json: str
) -> str:
    return sha256(
        f"architecture-command-v1/{actor.id}/{binding.workspace_id}/{binding.task_id}/{binding.repository_id}/{kind}\n{command_json}".encode()
    ).hexdigest()
