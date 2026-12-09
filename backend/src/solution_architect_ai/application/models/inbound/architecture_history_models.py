from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from solution_architect_ai.application.models.inbound.architecture_dto import ArchitectureDTO
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.publication_models import OperationView
from solution_architect_ai.application.models.inbound.task_models import (
    GitSha,
    TaskArchitectureStatus,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel

type ArtifactKind = Literal["A-01", "A-06", "A-07"]
type SourcePart = Literal["metadata", "content", "parsed"]


class GitRevisionEnvelope(ArchitectureDTO):
    kind: Literal["git"] = "git"
    task_id: UUID
    commit_sha: GitSha
    tree_sha: GitSha
    model_digest: str
    artifact_version: Literal["1"] = "1"


class RevisionView(ArchitectureDTO):
    revision: GitRevisionEnvelope
    parent_shas: tuple[str, ...]
    commit_bytes: str
    model: ArchitectureModel


class GitArtifactView(ArchitectureDTO):
    artifact: ArtifactKind
    revision: GitRevisionEnvelope
    model: ArchitectureModel


class DraftBaseReview(ArchitectureDTO):
    task_id: UUID
    draft_version: int
    old_base: GitSha | None
    new_head: GitSha
    draft_digest: str
    head_model_digest: str
    diff: ModelDiff
    reviewed_diff_digest: str


class AcceptDraftBase(ArchitectureDTO):
    operation_id: UUID
    expected_version: int
    old_base: GitSha | None
    new_head: GitSha
    reviewed_diff_digest: str


@dataclass(frozen=True)
class SourceContent:
    metadata: DocumentVersionView
    content: bytes


class DraftHistoryEntry(ArchitectureDTO):
    version: int
    base_head: str | None
    model_digest: str | None
    valid: bool
    author_name: str
    created_at: datetime


class PublicationHistoryEntry(ArchitectureDTO):
    observed_head: str | None
    reason: str
    author_name: str
    created_at: datetime
    operation: OperationView


class RepositoryHistory(ArchitectureDTO):
    status: TaskArchitectureStatus
    observed_main_head: GitSha | None
    drafts: tuple[DraftHistoryEntry, ...]
    publications: tuple[PublicationHistoryEntry, ...]


class RevisionFile(ArchitectureDTO):
    path: str
    content: str


class RevisionFiles(ArchitectureDTO):
    revision: GitRevisionEnvelope
    files: tuple[RevisionFile, ...]
