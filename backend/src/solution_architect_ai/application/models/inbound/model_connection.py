from typing import Literal

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode


class ModelConnection(DTO):
    config_digest: str
    model: str
    endpoint: str
    mode: Literal["local", "external", "fake"]
    structured_mode: StructuredMode


class CheckModel(DTO):
    config_digest: str
    model: str
    endpoint: str


class ModelCheckResult(DTO):
    chat_ok: bool
    structured_ok: bool
    error: str | None = None
