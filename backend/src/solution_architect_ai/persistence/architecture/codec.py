import json
from typing import ClassVar, Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from solution_architect_ai.application.protocols.architecture_protocols import DecodedModel
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue, ValidationResult
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    ArchitectureObject,
    Decision,
    Relationship,
    Source,
    View,
    ViewFolder,
)
from solution_architect_ai.domain.architecture.validation import validate_model
from solution_architect_ai.persistence.architecture.canonical import canonical_model

SCHEMA_VERSION: Final[str] = "1.0"


class JsonArchitectureCodec:
    def decode(self, raw: str) -> DecodedModel:
        return decode_model(raw)

    def encode(self, model: ArchitectureModel) -> str:
        return encode_model(model)


class ModelDocument(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", allow_inf_nan=False)
    schema_version: str
    workspace_id: UUID
    name: str
    objects: tuple[ArchitectureObject, ...]
    relationships: tuple[Relationship, ...]
    sources: tuple[Source, ...]
    decisions: tuple[Decision, ...]
    folders: tuple[ViewFolder, ...]
    views: tuple[View, ...]
    selected_object_ids: tuple[UUID, ...]
    tree_order: tuple[UUID, ...]

    def to_domain(self) -> ArchitectureModel:
        return ArchitectureModel(
            workspace_id=self.workspace_id,
            name=self.name,
            objects=self.objects,
            relationships=self.relationships,
            sources=self.sources,
            decisions=self.decisions,
            folders=self.folders,
            views=self.views,
            selected_object_ids=self.selected_object_ids,
            tree_order=self.tree_order,
        )


class DuplicateKey(ValueError):
    pass


def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    key: str
    value: object
    for key, value in pairs:
        if key in result:
            raise DuplicateKey(key)
        result[key] = value
    return result


def invalid_constant(value: str) -> None:
    raise ValueError(f"Non-finite JSON number: {value}")


def failure(code: str, field: str, message: str) -> DecodedModel:
    return DecodedModel(None, ValidationResult((ValidationIssue(code, None, field, message),)))


def decode_model(raw: str) -> DecodedModel:
    try:
        payload: object = json.loads(
            raw, object_pairs_hook=unique_keys, parse_constant=invalid_constant
        )
    except DuplicateKey as error:
        return failure("duplicate_key", str(error), "JSON repeats a key")
    except (ValueError, RecursionError):
        return failure("invalid_json", "$", "Expected a complete JSON document with finite numbers")
    if isinstance(payload, dict) and payload.get("schema_version") != SCHEMA_VERSION:
        return failure(
            "unsupported_version",
            "schema_version",
            f"Supported format: {SCHEMA_VERSION}; original input retained",
        )
    try:
        document: ModelDocument = ModelDocument.model_validate(payload)
    except ValidationError as error:
        issues: tuple[ValidationIssue, ...] = tuple(
            ValidationIssue("invalid_shape", None, ".".join(map(str, item["loc"])), item["msg"])
            for item in error.errors(include_url=False, include_context=False, include_input=False)
        )
        return DecodedModel(None, ValidationResult(issues))
    model: ArchitectureModel = document.to_domain()
    return DecodedModel(model, validate_model(model))


def encode_model(model: ArchitectureModel) -> str:
    model = canonical_model(model)
    document: ModelDocument = ModelDocument(
        schema_version=SCHEMA_VERSION,
        workspace_id=model.workspace_id,
        name=model.name,
        objects=model.objects,
        relationships=model.relationships,
        sources=model.sources,
        decisions=model.decisions,
        folders=model.folders,
        views=model.views,
        selected_object_ids=model.selected_object_ids,
        tree_order=model.tree_order,
    )
    return (
        json.dumps(
            document.model_dump(mode="json"),
            ensure_ascii=False,
            allow_nan=False,
            indent=2,
            sort_keys=True,
        )
        + "\n"
    )
