from typing import Literal

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode


class ModelConnection(DTO):
    config_digest: str
    model: str
    endpoint: str
    mode: Literal["local", "external", "fake"]
    structured_mode: StructuredMode
    output_limit: int


class CheckModel(DTO):
    config_digest: str
    model: str
    endpoint: str
    authorized_requests: Literal[2]


class ModelCheckResult(DTO):
    chat_ok: bool
    structured_ok: bool
    requests: int
    error: str | None = None
