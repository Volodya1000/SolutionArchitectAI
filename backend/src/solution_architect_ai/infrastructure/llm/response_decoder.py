import json
import re
from math import isfinite
from typing import Never

from pydantic import BaseModel, ValidationError
from pydantic_core import ErrorDetails

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.validation.source_language import (
    SourceLanguageValidationFailure,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredResponse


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
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID,
            retryable=True,
            diagnostic=schema_validation_diagnostic(error),
        ) from None


def schema_validation_diagnostic(error: ValidationError) -> str:
    first: ErrorDetails = error.errors(include_input=False, include_url=False)[0]
    cause: object = first.get("ctx", {}).get("error")
    if isinstance(cause, SourceLanguageValidationFailure):
        return cause.diagnostic
    path: str = ".".join(
        str(segment) if re.fullmatch(r"[A-Za-z_0-9]+", str(segment)) else "field"
        for segment in first["loc"]
    )[:100]
    return f"{path or '$'}: {first['type']}"
