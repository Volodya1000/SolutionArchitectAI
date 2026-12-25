"""Wire contract for a measured request. It cannot contain a URL or a verdict."""

from datetime import datetime
from typing import Annotated, Final, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictInt, field_validator, model_validator

from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.domain.architecture.request_timeout import MAX_TIMEOUT_MS

MAX_PLAN_NAME_LENGTH: Final[int] = 512
MAX_PLAN_QUOTE_LENGTH: Final[int] = 4096

type Milliseconds = Annotated[StrictInt, Field(gt=0, le=MAX_TIMEOUT_MS)]
type Digest = Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class TimeoutPlan(ImmutableDTO):
    schema_version: Literal["request-timeout/1"]
    task_id: UUID
    requirement_id: UUID
    revision: Annotated[StrictInt, Field(ge=1)]
    source_id: UUID
    version_id: UUID
    document_sha256: Digest
    quote: Annotated[str, Field(min_length=1, max_length=MAX_PLAN_QUOTE_LENGTH)]
    flow_id: UUID
    interaction_id: UUID
    caller_id: UUID
    receiver_id: UUID
    caller: Annotated[str, Field(min_length=1, max_length=MAX_PLAN_NAME_LENGTH)]
    receiver: Annotated[str, Field(min_length=1, max_length=MAX_PLAN_NAME_LENGTH)]
    dependency_digest: Digest
    limit_ms: Milliseconds


class HttpObservation(ImmutableDTO):
    kind: Literal["response"]
    status_code: Annotated[StrictInt, Field(ge=100, le=599)]


class FailedRequest(ImmutableDTO):
    kind: Literal["timeout", "network_error"]


class RequestMeasurement(ImmutableDTO):
    plan: TimeoutPlan
    run_id: UUID
    measured_at: AwareDatetime
    clock: Literal["monotonic"]
    environment: Literal["loopback", "integration", "production"]
    method: Literal["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]
    timeout_ms: Milliseconds
    simulated_delay_ms: Annotated[StrictInt, Field(ge=0, le=MAX_TIMEOUT_MS)] | None = None
    elapsed_us: Annotated[StrictInt, Field(gt=0, le=MAX_TIMEOUT_MS * 2_000)]
    result: Annotated[HttpObservation | FailedRequest, Field(discriminator="kind")]

    @field_validator("measured_at", mode="before")
    @classmethod
    def require_iso_timestamp(cls, value: object) -> datetime | str:
        if isinstance(value, datetime) or (isinstance(value, str) and "T" in value):
            return value
        raise ValueError("Expected an ISO 8601 timestamp with a time zone")

    @model_validator(mode="after")
    def verify_parameters(self) -> Self:
        if self.timeout_ms != self.plan.limit_ms:
            raise ValueError("The configured client timeout must equal the planned limit")
        if (self.environment == "loopback") != (self.simulated_delay_ms is not None):
            raise ValueError("Only a loopback test requires a simulated delay")
        if (
            self.simulated_delay_ms is not None
            and isinstance(self.result, HttpObservation)
            and self.elapsed_us < self.simulated_delay_ms * 1000
        ):
            raise ValueError("A loopback response cannot arrive before the simulated delay")
        return self
