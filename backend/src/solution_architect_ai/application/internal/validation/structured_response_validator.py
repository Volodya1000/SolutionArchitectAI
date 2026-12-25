from collections.abc import Callable

from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
    ValidationDiagnostic,
)
from solution_architect_ai.application.internal.validation.source_language import (
    SourceLanguageValidationFailure,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    ConflictAssessmentValidationFailure,
    DecisionReviewValidationFailure,
    EvidenceValidationFailure,
    SourceInventoryValidationFailure,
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
            diagnostic=ValidationDiagnostic(
                f"{error.field_path}: {error.feedback}"[:200], error.safe_rule
            ),
            source=error.source,
            payload_json=value.model_dump_json(),
        ) from None
    except SourceInventoryValidationFailure as error:
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID,
            retryable=True,
            diagnostic=error.diagnostic[:200],
            payload_json=value.model_dump_json(),
        ) from None
    except (DecisionReviewValidationFailure, ConflictAssessmentValidationFailure) as error:
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID,
            retryable=True,
            diagnostic=error.diagnostic[:200],
            payload_json=value.model_dump_json(),
        ) from None
    except ValueError:
        raise StructuredGenerationFailure(
            StructuredErrorCode.SCHEMA_INVALID,
            retryable=True,
            diagnostic="$: application validation failed",
        ) from None
