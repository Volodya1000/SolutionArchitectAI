from dataclasses import dataclass
from enum import StrEnum

from pydantic import BaseModel

from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.domain.messages import MessageRole


@dataclass(frozen=True)
class StructuredMessage:
    role: MessageRole
    content: str


class Renderer(StrEnum):
    LEGACY = "structured-4"
    CURRENT = "structured-5"


@dataclass(frozen=True)
class StructuredRequest:
    messages: tuple[StructuredMessage, ...]
    profile: ModelProfile
    correction_guidance: str | None = None
    retain_last_response: bool = False
    renderer: Renderer = Renderer.CURRENT


@dataclass(frozen=True)
class StructuredResponse[T: BaseModel]:
    text: str
    finish_reason: str | None
    refused: bool = False
    parsed: T | None = None
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass(frozen=True)
class BudgetUsage:
    requests: int
    network_failures: int
    corrections: int
