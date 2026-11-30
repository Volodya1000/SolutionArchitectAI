from collections.abc import Callable

from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import (
    EvidenceValidationFailure,
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.validation.source_language import (
    SourceLanguageValidationFailure,
)


def validate_value[T: BaseModel](value: T, validator: Callable[[T], None] | None) -> T:
    try:
        if validator is not None:
            validator(value)
        return value
    except SourceLanguageValidationFailure as error:
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID,
            retryable=True,
            diagnostic=error.diagnostic,
        ) from None
    except EvidenceValidationFailure as error:
        raise StructuredGenerationFailure(
            StructuredErrorCode.EVIDENCE_INVALID,
            retryable=True,
            diagnostic=f"{error.field_path}: {error.reason}"[:200],
        ) from None
    except ValueError:
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID,
            retryable=True,
            diagnostic="$: application validation failed; preserve the source language",
        ) from None
