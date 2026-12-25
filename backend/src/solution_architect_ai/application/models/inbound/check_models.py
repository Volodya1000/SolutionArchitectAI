from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.application.models.inbound.timeout_measurement import (
    RequestMeasurement,
    TimeoutPlan,
)
from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.deadline import CLOCK
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import AccessMode
from solution_architect_ai.domain.architecture.requirements import SourcePin

type Explanation = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)
]


class CheckBinding(ImmutableDTO):
    requirement_id: UUID
    revision: int
    source_id: UUID
    flow_id: UUID


class DeadlineRule(CheckBinding):
    kind: Literal["deadline"]
    limit: Annotated[str, Field(pattern=CLOCK)]
    excluded_conditions: Annotated[str, Field(max_length=600)] = ""
    zone: Literal["UTC", "Europe/Moscow"]
    applies_to: Literal["read", "write", "read_write"] | None = None


class ReadConfirmation(CheckBinding):
    kind: Literal["reading"]
    scope: Explanation
    reason: Explanation


class TimeoutRule(CheckBinding):
    kind: Literal["timeout"]
    measurement: RequestMeasurement | None = None


type CheckRule = DeadlineRule | ReadConfirmation | TimeoutRule


class CheckCommand(ImmutableDTO):
    task_id: UUID
    operation_id: UUID
    draft: DraftDiagramSource
    declaration: Annotated[CheckRule, Field(discriminator="kind")]


class CheckRecord(ImmutableDTO):
    command: CheckCommand
    actor_id: UUID
    author: str
    created_at: datetime
    validator: str
    dependency_digest: str
    requirement: str
    source: SourcePin
    flow: str
    access: AccessMode
    actual: str | None
    outcome: CheckOutcome | None
    verified: bool
    timeout_plan: TimeoutPlan | None = Field(default=None, exclude_if=lambda value: value is None)


class CheckJournal(ImmutableDTO):
    version: int | None
    draft: DraftDiagramSource | None
    issues: tuple[ValidationIssue, ...]
    history: tuple[CheckRecord, ...]
    current_ids: tuple[UUID, ...]
    risks: tuple[str, ...]
