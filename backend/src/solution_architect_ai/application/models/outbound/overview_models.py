from datetime import datetime
from uuid import UUID

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.application.models.inbound.overview_models import (
    OverviewIdentity,
    OverviewRequirement,
)
from solution_architect_ai.domain.runs import RunStatus


class StoredOverviewAnalysis(DTO):
    id: UUID
    status: RunStatus
    created_at: datetime
    cycle: int
    model: str


class StoredSelectedOverviewAnalysis(StoredOverviewAnalysis):
    resume_version: int
    coverage_complete: bool
    analysis_scope: str = ""
    requirements_count: int
    open_questions_count: int
    questions_count: int
    blocking_questions_count: int
    open_risks_count: int = 0
    resume_pending: bool
    invalid_questions_count: int = 0


class StoredOverviewQuestion(DTO):
    id: UUID
    revision: int
    text: str
    basis: str
    dependent_decision: str
    blocking: bool
    requirement_ids: list[UUID]
    requirements: list[OverviewRequirement]


class StoredOverviewView(DTO):
    id: UUID
    name: str
    kind: str


class StoredOverviewArchitecture(DTO):
    draft_version: int
    last_valid_version: int | None
    valid: bool
    analysis_id: UUID | None
    cycle: int | None
    resume_version: int | None
    views_count: int
    artifacts_available: bool = False
    views: list[StoredOverviewView]


class StoredTaskOverview(DTO):
    project: OverviewIdentity
    task: OverviewIdentity
    analyses: list[StoredOverviewAnalysis]
    selected_analysis: StoredSelectedOverviewAnalysis | None
    architecture: StoredOverviewArchitecture | None
    questions: list[StoredOverviewQuestion]
    next_question: StoredOverviewQuestion | None
    documents_count: int
