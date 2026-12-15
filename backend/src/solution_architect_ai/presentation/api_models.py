from typing import Literal

from pydantic import BaseModel, Field, JsonValue

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.architecture_dto import ArchitectureDTO


class ApiFailure(DTO):
    code: str


class ReviewFailure(ApiFailure):
    available_tokens: int | None = None
    estimated_tokens: int | None = None


class ApiValidationIssue(BaseModel):
    loc: list[str | int]
    msg: str
    type: str
    input: JsonValue = None
    ctx: dict[str, JsonValue] | None = None


class ApiValidationFailure(DTO):
    detail: list[ApiValidationIssue]


class APIError(DTO):
    code: Literal["not_found", "conflict", "database_unavailable"]


class HealthStatus(DTO):
    status: Literal["alive", "ready"]


class DraftFailure(ArchitectureDTO):
    code: str
    message: str


class DocumentErrorView(DTO):
    code: str = Field(min_length=1)
