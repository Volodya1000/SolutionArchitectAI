from typing import ClassVar, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from solution_architect_ai.domain.architecture.common import EntityRevision


class EvaluationModel(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", strict=True, frozen=True, hide_input_in_errors=True, allow_inf_nan=False
    )


class ManifestFile(EvaluationModel):
    path: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    size_bytes: int = Field(ge=1)
    kind: Literal["source", "parsed", "runtime", "input", "annotation"]


class ManifestCase(EvaluationModel):
    case_id: str
    input_path: str
    annotation_path: str


class DatasetManifest(EvaluationModel):
    schema_version: Literal["design-evaluation-manifest-1"]
    dataset_version: Literal["design-reporting-v1"]
    annotation_version: Literal["design-reporting-annotation-v1"]
    frozen_before_prompt_tuning: Literal[True]
    files: tuple[ManifestFile, ...]
    cases: tuple[ManifestCase, ...]


class InputDocument(EvaluationModel):
    source_path: str
    parsed_path: str
    original_name: str
    mime_type: Literal["text/markdown"]


class VerifiedFact(EvaluationModel):
    fact_id: str
    subject: EntityRevision
    source_id: UUID
    statement: str


class CaseInput(EvaluationModel):
    schema_version: Literal["design-evaluation-input-1"]
    case_id: str
    question: str = Field(min_length=1)
    task_id: UUID
    chat_id: UUID
    runtime_path: str
    documents: tuple[InputDocument, ...]
    selected_requirement: EntityRevision
    selected_view_id: UUID
    facts: tuple[VerifiedFact, ...]


class RubricAssertion(EvaluationModel):
    assertion_id: str
    metric: Literal[
        "faithfulness",
        "citation_faithfulness",
        "completeness",
        "operation",
        "alternative",
        "inventions",
    ]
    predicate: str
    expected: JsonValue
    explanation: str
    subject_refs: tuple[EntityRevision, ...] = ()
    source_ids: tuple[UUID, ...] = ()


class CaseAnnotation(EvaluationModel):
    schema_version: Literal["design-evaluation-annotation-1"]
    case_id: str
    expected_outcomes: tuple[Literal["ready", "needs_input", "boundary"], ...]
    required_reactions: tuple[str, ...] = Field(min_length=1)
    allowed: tuple[str, ...] = Field(min_length=1)
    forbidden: tuple[str, ...] = Field(min_length=1)
    assertions: tuple[RubricAssertion, ...] = Field(min_length=1)
