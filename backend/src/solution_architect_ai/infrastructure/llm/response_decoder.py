import json
import logging
from math import isfinite
from typing import Final, Never, get_args

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
    ValidationDiagnostic,
)
from solution_architect_ai.application.internal.validation.source_language import (
    SourceLanguageValidationFailure,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredResponse

logger: Final[logging.Logger] = logging.getLogger(__name__)


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    values: dict[str, object] = {}
    key: str
    value: object
    for key, value in pairs:
        if key in values:
            raise ValueError("Duplicate JSON key")
        values[key] = value
    return values


def reject_constant(_value: str) -> Never:
    raise ValueError("JSON numbers must be finite")


def finite_float(value: str) -> float:
    parsed: float = float(value)
    if not isfinite(parsed):
        raise ValueError("JSON numbers must be finite")
    return parsed


class PydanticResponseDecoder:
    def decode[T: BaseModel](self, response: StructuredResponse[T], schema: type[T]) -> T:
        return decode_response(response, schema)


def decode_response[T: BaseModel](response: StructuredResponse[T], schema: type[T]) -> T:
    if response.refused:
        raise StructuredGenerationFailure(StructuredErrorCode.REFUSAL)
    if response.finish_reason == "length":
        raise StructuredGenerationFailure(StructuredErrorCode.TRUNCATED_RESPONSE)
    if response.finish_reason != "stop":
        raise StructuredGenerationFailure(StructuredErrorCode.INVALID_RESPONSE)
    if not response.text.strip():
        raise StructuredGenerationFailure(StructuredErrorCode.EMPTY_RESPONSE)
    try:
        json.loads(
            response.text,
            object_pairs_hook=unique_object,
            parse_constant=reject_constant,
            parse_float=finite_float,
        )
    except (ValueError, RecursionError) as error:
        raise StructuredGenerationFailure(
            StructuredErrorCode.JSON_INVALID,
            retryable=True,
            diagnostic=f"$: invalid JSON ({type(error).__name__})",
        ) from None
    try:
        return schema.model_validate_json(response.text, strict=True)
    except ValidationError as error:
        first: ErrorDetails = error.errors(include_input=False, include_url=False)[0]
        path: str = schema_validation_path(first["loc"], schema)
        logger.warning(
            "structured_schema_validation_failed schema=%s field=%s error_type=%s",
            schema.__name__,
            path,
            first["type"],
        )
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID,
            retryable=True,
            diagnostic=ValidationDiagnostic(
                schema_validation_diagnostic(error, schema), f"{path}: {first['type']}"
            ),
        ) from None


def schema_validation_path(location: tuple[int | str, ...], schema: type[BaseModel]) -> str:
    # Extra-property names and mapping keys may contain response data. Only log
    # names declared by the contract; collection indices remain useful diagnostics.
    names: set[str] = schema_field_names(schema)
    return (
        ".".join(
            str(segment) if isinstance(segment, int) or segment in names else "field"
            for segment in location
        )[:100]
        or "$"
    )


def schema_field_names(schema: type[BaseModel]) -> set[str]:
    names: set[str] = set()
    pending: list[object] = [schema]
    visited: set[type[BaseModel]] = set()
    annotation: object
    while pending:
        annotation = pending.pop()
        if not (isinstance(annotation, type) and issubclass(annotation, BaseModel)):
            pending.extend(get_args(annotation))
            continue
        if annotation in visited:
            continue
        visited.add(annotation)
        names.update(annotation.model_fields)
        pending.extend(field.annotation for field in annotation.model_fields.values())
    return names


def schema_validation_diagnostic(error: ValidationError, schema: type[BaseModel]) -> str:
    first: ErrorDetails = error.errors(include_input=False, include_url=False)[0]
    cause: object = first.get("ctx", {}).get("error")
    if isinstance(cause, SourceLanguageValidationFailure):
        return cause.diagnostic
    path: str = schema_validation_path(first["loc"], schema)
    return f"{path}: {first['type']}"
