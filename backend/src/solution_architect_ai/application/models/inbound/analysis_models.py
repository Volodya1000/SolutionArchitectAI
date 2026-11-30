from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.architecture_dto import ArchitectureDTO
from solution_architect_ai.application.models.inbound.publication_models import PublicationResult
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class ImportAnalysis(ArchitectureDTO):
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=0)]
    run_id: UUID
    expected_cycle: Annotated[int, Field(ge=0)]
    expected_resume_version: Annotated[int, Field(ge=0)]


class RevisionEnvelope(ArchitectureDTO):
    kind: Literal["draft"] = "draft"
    task_id: UUID
    draft_version: int
    model_digest: str
    analysis_id: UUID
    cycle: int
    artifact_version: Literal["1"] = "1"


class AnalysisArtifactView(ArchitectureDTO):
    artifact: Literal["A-01", "A-06", "A-07"]
    revision: RevisionEnvelope
    model: ArchitectureModel
    publications: tuple[PublicationResult, ...] = ()
