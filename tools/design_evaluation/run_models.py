from datetime import datetime
from typing import Literal

from pydantic import Field

from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_preview_models import DesignDelta
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from tools.design_evaluation.models import EvaluationModel


class EvaluationProfile(EvaluationModel):
    model: str = Field(min_length=1)
    endpoint: str | None = None
    model_revision: str = "unavailable"
    quantization: str = "unavailable"
    runtime: str = "unavailable"
    hardware: str = "unavailable"
    thinking: str = "unavailable; controlled by the model server"
    mode: StructuredMode = StructuredMode.JSON_TEXT
    context_window: int = Field(default=65536, gt=0)
    output_limit: int = Field(default=4096, gt=0)
    service_tokens: int = Field(default=256, ge=0)
    temperature: float = Field(default=0.0, ge=0)
    seed: int | None = None
    request_timeout: float = Field(default=60.0, gt=0)
    deadline: float = Field(default=180.0, gt=0)
    max_requests: int = Field(default=4, ge=1)
    network_retries: int = Field(default=1, ge=0)
    correction_retries: int = Field(default=2, ge=0)
    parallelism: Literal[1] = 1


class AttemptResult(EvaluationModel):
    attempt: int
    messages_json: str
    prompt_sha256: str
    schema_document: str
    schema_sha256: str
    content: str | None
    finish_reason: str | None
    error_code: str | None
    error_detail: str | None
    elapsed_seconds: float
    input_tokens: int | None
    output_tokens: int | None


class RunResult(EvaluationModel):
    case_id: str
    repetition: int
    input_sha256: str
    pack_sha256: str
    pack_json: str
    model_called: bool
    result: DesignResponse | None
    application_verdict: str
    diff: tuple[DesignDelta, ...]
    diagnostics: tuple[ValidationIssue, ...]
    error_code: str | None
    error_class: str | None
    error_detail: str | None
    attempts: tuple[AttemptResult, ...]
    requests_reserved: int
    network_failures: int
    corrections: int
    total_seconds: float
    request_seconds: float
    queue_seconds: None = None
    usage_note: str = "Null usage/queue fields mean unavailable; no estimate substitutes for usage."
    manual_assessment: Literal["pending"] = "pending"


class CaseIdentity(EvaluationModel):
    case_id: str
    input_sha256: str
    pack_sha256: str
    prompt_sha256: str
    schema_sha256: str


class EvaluationReport(EvaluationModel):
    schema_version: Literal["design-evaluation-report-1"] = "design-evaluation-report-1"
    mode: Literal["validation_only", "real"]
    created_at: datetime
    application_sha: str
    dataset_version: str
    annotation_version: str
    manifest_sha256: str
    profile: EvaluationProfile | None
    repetitions: int
    cases: tuple[CaseIdentity, ...]
    runs: tuple[RunResult, ...]
    model_calls: int
    semantic_acceptance: Literal["open"] = "open"
    human_verdict: Literal["not_received"] = "not_received"
    notes: tuple[str, ...] = (
        "Validation-only and preflight stops are not successful LLM answers.",
        "Inspect all attempts, including empty content, errors and corrected outputs.",
        "An architect must assess independent annotations and record metric numerators/denominators.",
    )
