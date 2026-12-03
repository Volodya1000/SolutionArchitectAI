from dataclasses import dataclass
from datetime import datetime
from typing import Final, Literal
from uuid import UUID

from pydantic import TypeAdapter

from solution_architect_ai.application.models.inbound.applicability_models import (
    ApplicabilityChoice,
)


@dataclass(frozen=True)
class ApplicabilityAudit:
    actor_id: UUID
    actor_name: str
    decided_at: datetime
    operation_id: UUID


@dataclass(frozen=True)
class ApplicabilityReview:
    version: Literal["architect-applicability/v1"]
    id: UUID
    snapshot_digest: str
    choices: tuple[ApplicabilityChoice, ...]
    audit: ApplicabilityAudit


REVIEW: Final[TypeAdapter[ApplicabilityReview]] = TypeAdapter(ApplicabilityReview)
