from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from solution_architect_ai.domain.architecture.diagnostics import ValidationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel


@dataclass(frozen=True)
class DecodedModel:
    model: ArchitectureModel | None
    validation: ValidationResult


@dataclass(frozen=True)
class DraftRevision:
    task_id: UUID
    version: int
    last_valid_version: int | None
    raw_json: str
    canonical_json: str | None
    validation: ValidationResult
    author_id: UUID
    author_name: str
    created_at: datetime


class ArchitectureCodec(Protocol):
    def decode(self, raw: str) -> DecodedModel: ...
    def encode(self, model: ArchitectureModel) -> str: ...


class ArchitectureStore(Protocol):
    async def current(self, task_id: UUID, *, lock: bool = False) -> DraftRevision | None: ...
    async def revision(self, task_id: UUID, version: int) -> DraftRevision: ...
    async def append(
        self,
        task_id: UUID,
        expected_version: int,
        raw_json: str,
        canonical_json: str | None,
        *,
        validation: ValidationResult,
    ) -> DraftRevision: ...
