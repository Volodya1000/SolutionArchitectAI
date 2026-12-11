from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.chat_dto import DTO
from solution_architect_ai.domain.runs import RunStatus


class OverviewIdentity(DTO):
    id: UUID
    title: str


class OverviewAnalysis(DTO):
    id: UUID
    status: RunStatus
    created_at: datetime
    cycle: int
    model: str
    href: str


class OverviewAnalyses(DTO):
    items: list[OverviewAnalysis]
    has_more: bool


class SelectedOverviewAnalysis(OverviewAnalysis):
    resume_version: int
    resume_pending: bool
    coverage_complete: bool
    analysis_scope: str = ""
    requirements_count: int
    open_questions_count: int
    questions_count: int
    blocking_questions_count: int
    open_risks_count: int = 0


class OverviewRequirement(DTO):
    id: UUID
    text: str


class OverviewQuestion(DTO):
    id: UUID
    revision: int
    text: str
    basis: str
    dependent_decision: str
    blocking: bool
    requirement_ids: list[UUID]
    requirements: list[OverviewRequirement]
    href: str


class OverviewArchitectureView(DTO):
    id: UUID
    name: str
    kind: str
    href: str


class OverviewAnalysisArtifact(DTO):
    artifact: Literal["A-01", "A-06", "A-07"]
    href: str


class OverviewArchitecture(DTO):
    draft_version: int
    last_valid_version: int | None
    valid: bool
    analysis_id: UUID | None
    cycle: int | None
    selected_analysis_matches: bool
    views_count: int
    views: list[OverviewArchitectureView]
    has_more_views: bool
    ready_artifacts_count: Literal[0] = 0
    expected_artifacts_count: Literal[7] = 7
    available_artifacts: list[OverviewAnalysisArtifact]


class OverviewMetricKind(StrEnum):
    REQUIREMENTS = "requirements"
    QUESTIONS = "questions"
    VIEWS = "views"
    ARTIFACTS = "artifacts"


class OverviewMetric(DTO):
    kind: OverviewMetricKind
    count: Annotated[int, Field(ge=0)]
    expected_count: int | None = None
    href: str


class OverviewActionKind(StrEnum):
    UPLOAD_DOCUMENTS = "upload_documents"
    VIEW_DOCUMENTS = "view_documents"
    START_ANALYSIS = "start_analysis"
    ANSWER_QUESTION = "answer_question"
    VIEW_ANALYSIS = "view_analysis"
    VIEW_ARCHITECTURE = "view_architecture"


class OverviewAction(DTO):
    kind: OverviewActionKind
    href: str
    question_id: UUID | None = None
    question: OverviewQuestion | None = None


class OverviewLinks(DTO):
    questions: str
    analysis: str | None
    architecture: str
    documents: str = "/documents"


class TaskOverview(DTO):
    documents_count: int
    project: OverviewIdentity
    task: OverviewIdentity
    analyses: OverviewAnalyses
    selected_analysis: SelectedOverviewAnalysis | None
    architecture: OverviewArchitecture | None
    metrics: list[OverviewMetric]
    questions: Annotated[list[OverviewQuestion], Field(max_length=2)]
    next_action: OverviewAction
    links: OverviewLinks
