"""Revision-pinned task decision history and its recorded evidence."""

from datetime import datetime
from uuid import UUID

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import Decision
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)


class DecisionOrigin(DTO):
    proposal_id: UUID
    chat_id: UUID
    message_id: UUID
    request_text: str
    created_at: datetime
    decided_at: datetime
    actor_name: str


class DecisionMemoryEntry(DTO):
    decision: Decision
    display_title: str
    rationale: str
    origin: DecisionOrigin | None
    requirements: tuple[Requirement, ...]
    rules: tuple[ArchitectureRule, ...]
    sources: tuple[SourcePin, ...]
    missing_links: tuple[str, ...]
    applicable: bool


class DecisionMemorySnapshot(DTO):
    task_id: UUID
    version: int
    model_digest: str
    created_at: datetime


class DecisionMemoryView(DecisionMemorySnapshot):
    decisions: tuple[DecisionMemoryEntry, ...]
    accepted_grounds: tuple[EntityRevision, ...]


class DecisionMemoryDetail(DecisionMemorySnapshot):
    entry: DecisionMemoryEntry
