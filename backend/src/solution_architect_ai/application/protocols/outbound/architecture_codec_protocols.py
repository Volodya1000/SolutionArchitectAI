from typing import Protocol

from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class ArchitectureCodec(Protocol):
    def decode(self, raw: str) -> DecodedModel: ...
    def encode(self, model: ArchitectureModel) -> str: ...
