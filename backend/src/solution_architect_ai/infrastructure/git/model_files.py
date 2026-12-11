import json
import re
from typing import ClassVar, Final, Literal
from uuid import UUID, uuid5

from pydantic import BaseModel, ConfigDict, JsonValue, TypeAdapter

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.git_models import (
    EntityDiff,
    FileDiff,
    ModelDiff,
)
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.application.models.outbound.git_models import ModelFile
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel

COLLECTIONS: Final[tuple[str, ...]] = (
    "objects",
    "relationships",
    "requirements",
    "rules",
    "sources",
    "decisions",
    "checks",
    "views",
)
JSON_OBJECT: Final[TypeAdapter[dict[str, JsonValue]]] = TypeAdapter(dict[str, JsonValue])
UUID_PATH: Final[str] = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
ENTITY_PATH: Final[re.Pattern[str]] = re.compile(rf"({'|'.join(COLLECTIONS)})/({UUID_PATH})\.json")


class AnalysisIndex(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    run_id: UUID
    cycle: int


class ModelManifest(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    format_id: Literal["saa-runtime"]
    schema_version: Literal["1.1"]
    layout_version: Literal[1]
    workspace_id: UUID
    name: str
    indexes: dict[str, tuple[UUID, ...]]
    check_report_id: UUID
    scope_id: UUID | None
    analysis: AnalysisIndex | None


def canonical_json(value: JsonValue) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n"


def model_files(codec: ArchitectureCodec, model: ArchitectureModel) -> tuple[ModelFile, ...]:
    payload: dict[str, JsonValue] = JSON_OBJECT.validate_json(codec.encode(model))
    files: dict[str, str]
    indexes: dict[str, JsonValue]
    files, indexes = catalogue_files(payload)
    report_id: UUID = uuid5(model.workspace_id, "architecture-check-report-v1")
    files[f"check-reports/{report_id}.json"] = canonical_json(payload["check_report"])
    if model.scope is not None:
        files[f"scopes/{model.scope.task_id}.json"] = canonical_json(payload["scope"])
    if model.analysis is not None:
        files[f"analyses/{model.analysis.run_id}/{model.analysis.cycle}.json"] = canonical_json(
            payload["analysis"]
        )
    files["view-tree.json"] = canonical_json(
        {key: payload[key] for key in ("folders", "selected_object_ids", "tree_order")}
    )
    files["model.json"] = canonical_json(
        {
            "format_id": "saa-runtime",
            "schema_version": "1.1",
            "layout_version": 1,
            "workspace_id": str(model.workspace_id),
            "name": model.name,
            "indexes": indexes,
            "check_report_id": str(report_id),
            "scope_id": str(model.scope.task_id) if model.scope else None,
            "analysis": {"run_id": str(model.analysis.run_id), "cycle": model.analysis.cycle}
            if model.analysis
            else None,
        }
    )
    if any(not allowed_path(path) for path in files):
        raise ArchitectureFailure("git_model_invalid", "Model contains a path outside layout v1")
    return tuple(ModelFile(path, content) for path, content in sorted(files.items()))


def unpack_document(files: tuple[ModelFile, ...]) -> dict[str, JsonValue]:
    by_path: dict[str, str] = {file.path: file.content for file in files}
    validate_wire_files(by_path)
    manifest: ModelManifest = ModelManifest.model_validate_json(by_path["model.json"])
    if set(manifest.indexes) != set(COLLECTIONS) or len(by_path) != len(files):
        raise ValueError("Unexpected or duplicate model index")
    payload: dict[str, JsonValue] = {
        "format_id": manifest.format_id,
        "schema_version": manifest.schema_version,
        "workspace_id": str(manifest.workspace_id),
        "name": manifest.name,
    }
    collection: str
    for collection in COLLECTIONS:
        payload[collection] = [
            JSON_OBJECT.validate_json(by_path[f"{collection}/{identifier}.json"])
            for identifier in manifest.indexes[collection]
        ]
    view_tree: dict[str, JsonValue] = JSON_OBJECT.validate_json(by_path["view-tree.json"])
    if set(view_tree) != {"folders", "selected_object_ids", "tree_order"}:
        raise ValueError("Unexpected view tree fields")
    payload.update(view_tree)
    payload["check_report"] = JSON_OBJECT.validate_json(
        by_path[f"check-reports/{manifest.check_report_id}.json"]
    )
    payload["scope"] = (
        JSON_OBJECT.validate_json(by_path[f"scopes/{manifest.scope_id}.json"])
        if manifest.scope_id
        else None
    )
    payload["analysis"] = (
        JSON_OBJECT.validate_json(
            by_path[f"analyses/{manifest.analysis.run_id}/{manifest.analysis.cycle}.json"]
        )
        if manifest.analysis
        else None
    )
    validate_file_indexes(manifest, by_path)
    return payload


def validate_file_indexes(manifest: ModelManifest, by_path: dict[str, str]) -> None:
    expected: set[str] = {
        "model.json",
        "view-tree.json",
        f"check-reports/{manifest.check_report_id}.json",
    }
    expected.update(indexed_record_paths(manifest.indexes, by_path))
    if manifest.scope_id is not None:
        scope_path: str = f"scopes/{manifest.scope_id}.json"
        if JSON_OBJECT.validate_json(by_path[scope_path]).get("task_id") != str(manifest.scope_id):
            raise ValueError("Scope ID contradicts its index")
        expected.add(scope_path)
    if manifest.analysis is not None:
        analysis_path: str = f"analyses/{manifest.analysis.run_id}/{manifest.analysis.cycle}.json"
        analysis: dict[str, JsonValue] = JSON_OBJECT.validate_json(by_path[analysis_path])
        if (analysis.get("run_id"), analysis.get("cycle")) != (
            str(manifest.analysis.run_id),
            manifest.analysis.cycle,
        ):
            raise ValueError("Analysis identity contradicts its index")
        expected.add(analysis_path)
    if set(by_path) != expected:
        raise ValueError("Files contradict the fixed model indexes")


def restore_model(codec: ArchitectureCodec, files: tuple[ModelFile, ...]) -> ArchitectureModel:
    payload: dict[str, JsonValue] = unpack_document(files)
    decoded: DecodedModel = codec.decode(canonical_json(payload))
    if decoded.model is None or not decoded.validation.valid:
        raise ArchitectureFailure("git_model_invalid", "Git tree is not a complete runtime model")
    return decoded.model


def file_difference(path: str, before: str | None, after: str | None) -> FileDiff:
    change: Literal["added", "changed", "deleted"] = "changed"
    if before is None:
        change = "added"
    elif after is None:
        change = "deleted"
    return FileDiff(path, change, before, after)


def entity_difference(file: FileDiff) -> EntityDiff | None:
    match: re.Match[str] | None = ENTITY_PATH.fullmatch(file.path)
    if match is None:
        return None
    old_record: dict[str, JsonValue] = (
        JSON_OBJECT.validate_json(file.before) if file.before is not None else {}
    )
    new_record: dict[str, JsonValue] = (
        JSON_OBJECT.validate_json(file.after) if file.after is not None else {}
    )
    fields: tuple[str, ...] = tuple(
        key
        for key in sorted(old_record.keys() | new_record.keys())
        if old_record.get(key) != new_record.get(key)
    )
    return EntityDiff(match[1], UUID(match[2]), file.change, fields)


def diff_files(
    from_sha: str, to_sha: str, old: tuple[ModelFile, ...], new: tuple[ModelFile, ...]
) -> ModelDiff:
    before: dict[str, str] = {file.path: file.content for file in old}
    after: dict[str, str] = {file.path: file.content for file in new}
    files: tuple[FileDiff, ...] = tuple(
        file_difference(path, before.get(path), after.get(path))
        for path in sorted(before.keys() | after.keys())
        if before.get(path) != after.get(path)
    )
    entities: tuple[EntityDiff, ...] = tuple(
        entity for file in files if (entity := entity_difference(file)) is not None
    )
    return ModelDiff(from_sha, to_sha, files, entities)


def allowed_path(path: str) -> bool:
    return (
        path in {"model.json", "view-tree.json"}
        or ENTITY_PATH.fullmatch(path) is not None
        or re.fullmatch(
            rf"(?:check-reports|scopes)/{UUID_PATH}\.json|analyses/{UUID_PATH}/(?:0|[1-9][0-9]*)\.json",
            path,
        )
        is not None
    )


def validate_wire_files(by_path: dict[str, str]) -> None:
    path: str
    content: str
    for path, content in by_path.items():
        if not allowed_path(path) or canonical_json(JSON_OBJECT.validate_json(content)) != content:
            raise ValueError("Expected canonical layout-v1 JSON files")


def indexed_record_paths(indexes: dict[str, tuple[UUID, ...]], by_path: dict[str, str]) -> set[str]:
    paths: set[str] = set()
    collection: str
    identifiers: tuple[UUID, ...]
    for collection, identifiers in indexes.items():
        if tuple(sorted(set(identifiers), key=str)) != identifiers:
            raise ValueError("Noncanonical ID index")
        identifier: UUID
        for identifier in identifiers:
            paths.add(indexed_record_file(collection, identifier, by_path))
    return paths


def catalogue_files(payload: dict[str, JsonValue]) -> tuple[dict[str, str], dict[str, JsonValue]]:
    files: dict[str, str] = {}
    indexes: dict[str, JsonValue] = {}
    collection: str
    for collection in COLLECTIONS:
        values: JsonValue = payload[collection]
        if not isinstance(values, list):
            raise ValueError("Expected an ID collection")
        indexes[collection] = []
        identifiers: list[JsonValue] = []
        value: JsonValue
        for value in values:
            record: dict[str, JsonValue] = JSON_OBJECT.validate_python(value)
            identifier: str = str(UUID(str(record["id"])))
            files[f"{collection}/{identifier}.json"] = canonical_json(record)
            identifiers.append(identifier)
        indexes[collection] = identifiers
    return files, indexes


def indexed_record_file(collection: str, identifier: UUID, by_path: dict[str, str]) -> str:
    path: str = f"{collection}/{identifier}.json"
    if JSON_OBJECT.validate_json(by_path[path]).get("id") != str(identifier):
        raise ValueError("Record ID contradicts its index")
    return path
