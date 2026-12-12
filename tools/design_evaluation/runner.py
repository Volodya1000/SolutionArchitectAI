import asyncio
import json
from datetime import UTC, datetime
from hashlib import sha256
from time import monotonic
from typing import Final
from uuid import UUID, uuid5

from pydantic import BaseModel, TypeAdapter

from solution_architect_ai.application.errors.structured_errors import (
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.design.design_context import (
    build_context,
)
from solution_architect_ai.application.internal.architecture.review.preview import (
    preview,
)
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.internal.models.execution_budget import (
    ExecutionBudget,
)
from solution_architect_ai.application.internal.policies.generation_policy import (
    GenerationPolicy,
)
from solution_architect_ai.application.internal.prompts.design_prompt import (
    design_messages,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    render_messages,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    StructuredModel,
)
from solution_architect_ai.infrastructure.concurrency.execution import (
    AsyncioTechnicalExecution,
)
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import (
    PydanticResponseDecoder,
    decode_response,
)
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import EvaluationCase, EvaluationDataset
from tools.design_evaluation.run_models import (
    AttemptResult,
    CaseIdentity,
    EvaluationProfile,
    EvaluationReport,
    RunResult,
)

MESSAGES: Final[TypeAdapter[tuple[StructuredMessage, ...]]] = TypeAdapter(
    tuple[StructuredMessage, ...]
)
PROPOSAL_NAMESPACE: Final[UUID] = UUID("af55e669-01e2-4f3b-80c9-52a97fa6cd3c")


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def model_profile(profile: EvaluationProfile) -> ModelProfile:
    return ModelProfile(
        profile.model,
        profile.mode,
        profile.context_window,
        profile.output_limit,
        profile.service_tokens,
    )


def case_context(case: EvaluationCase) -> DesignContext:
    return build_context(
        case.model,
        case.input.selected_requirement,
        case.input.selected_view_id,
        case.input.question,
    )


def rendered_request(request: StructuredRequest, schema: type[BaseModel]) -> str:
    return MESSAGES.dump_json(render_messages(request, schema)).decode()


def response_diagnostic[T: BaseModel](
    response: StructuredResponse[T], schema: type[T], context: DesignContext
) -> tuple[str | None, str | None]:
    try:
        result: T = decode_response(response, schema)
        if isinstance(result, DesignResponse):
            validate_design(result, context)
    except StructuredGenerationFailure as error:
        return error.reason.value, error.diagnostic
    except EvidenceValidationFailure as error:
        return "evidence_invalid", f"{error.field_path}: {error.reason}"
    return None, None


def response_fields[T: BaseModel](
    response: StructuredResponse[T] | None,
) -> tuple[str | None, str | None, int | None, int | None]:
    if response is None:
        return None, None, None, None
    return (
        response.text,
        response.finish_reason,
        response.input_tokens or None,
        response.output_tokens or None,
    )


class ObservedModel:
    def __init__(self, adapter: StructuredModel, context: DesignContext) -> None:
        self.adapter: StructuredModel = adapter
        self.context: DesignContext = context
        self.attempts: list[AttemptResult] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        messages: str = rendered_request(request, schema)
        schema_document: str = json.dumps(
            schema.model_json_schema(), ensure_ascii=False, sort_keys=True
        )
        started: float = monotonic()
        response: StructuredResponse[T] | None = None
        error_code: str | None = None
        error_detail: str | None = None
        try:
            response = await self.adapter.invoke(request, schema)
            error_code, error_detail = response_diagnostic(response, schema, self.context)
            return response
        except StructuredGenerationFailure as error:
            error_code, error_detail = error.reason.value, error.diagnostic
            raise
        except asyncio.CancelledError:
            error_code = "cancelled_or_request_timeout"
            raise
        finally:
            content: str | None
            finish_reason: str | None
            input_tokens: int | None
            output_tokens: int | None
            content, finish_reason, input_tokens, output_tokens = response_fields(response)
            self.attempts.append(
                AttemptResult(
                    attempt=len(self.attempts) + 1,
                    messages_json=messages,
                    prompt_sha256=digest(messages),
                    schema_document=schema_document,
                    schema_sha256=digest(schema_document),
                    content=content,
                    finish_reason=finish_reason,
                    error_code=error_code,
                    error_detail=error_detail,
                    elapsed_seconds=monotonic() - started,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                )
            )


def case_identity(case: EvaluationCase, profile: EvaluationProfile) -> CaseIdentity:
    context: DesignContext = case_context(case)
    request: StructuredRequest = StructuredRequest(design_messages(context), model_profile(profile))
    return CaseIdentity(
        case_id=case.case_id,
        input_sha256=digest(case.model_payload()),
        pack_sha256=context.input_digest,
        prompt_sha256=digest(rendered_request(request, DesignResponse)),
        schema_sha256=digest(
            json.dumps(DesignResponse.model_json_schema(), ensure_ascii=False, sort_keys=True)
        ),
    )


def evaluation_report(
    dataset: EvaluationDataset,
    application_sha: str,
    profile: EvaluationProfile | None = None,
    repetitions: int = 0,
) -> EvaluationReport:
    request_profile: EvaluationProfile = (
        profile if profile is not None else EvaluationProfile(model="unconfigured; validation only")
    )
    return EvaluationReport(
        mode="validation_only" if profile is None else "real",
        created_at=datetime.now(UTC),
        application_sha=application_sha,
        dataset_version=dataset.version,
        annotation_version=dataset.annotation_version,
        manifest_sha256=dataset.manifest_sha256,
        profile=profile,
        repetitions=repetitions,
        cases=tuple(case_identity(case, request_profile) for case in dataset.cases),
        runs=(),
        model_calls=0,
    )


def generator_for(
    adapter: StructuredModel, profile: EvaluationProfile
) -> StructuredOutputGenerator:
    return StructuredOutputGenerator(
        adapter,
        GenerationPolicy(
            1,
            profile.deadline,
            profile.network_retries + profile.correction_retries,
            profile.max_requests,
            0.1,
            profile.context_window - profile.output_limit,
            backoff_max=1,
            jitter=0,
        ),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )


async def evaluate_case(
    case: EvaluationCase,
    profile: EvaluationProfile,
    adapter: StructuredModel,
    repetition: int,
    context_override: DesignContext | None = None,
) -> RunResult:
    context: DesignContext = (
        context_override if context_override is not None else case_context(case)
    )
    observed: ObservedModel = ObservedModel(adapter, context)
    budget: ExecutionBudget = ExecutionBudget(
        profile.max_requests,
        monotonic() + profile.deadline,
        profile.request_timeout,
        network_retries=profile.network_retries,
        correction_retries=profile.correction_retries,
    )
    started: float = monotonic()
    response: DesignResponse | None = None
    candidate: DesignPreview = DesignPreview(DesignPreviewStatus.INVALID)
    error_code: str | None = None
    error_class: str | None = None
    error_detail: str | None = None
    try:
        response = await ArchitectureDesignAgent(generator_for(observed, profile)).design(
            context, model_profile(profile), budget
        )
        candidate = preview(
            context,
            response,
            uuid5(PROPOSAL_NAMESPACE, f"{case.case_id}/{repetition}"),
            JsonArchitectureCodec(),
        )
    except (StructuredGenerationFailure, ValueError, OSError, RuntimeError) as error:
        error_code = (
            error.reason.value
            if isinstance(error, StructuredGenerationFailure)
            else type(error).__name__
        )
        error_class, error_detail = type(error).__name__, str(error)
    return RunResult(
        case_id=case.case_id,
        repetition=repetition,
        input_sha256=digest(case.model_payload()),
        pack_sha256=context.input_digest,
        pack_json=context.manifest_json,
        model_called=bool(observed.attempts),
        result=response,
        application_verdict=candidate.status.value if response is not None else "not_run",
        diff=candidate.diff,
        diagnostics=candidate.diagnostics,
        error_code=error_code,
        error_class=error_class,
        error_detail=error_detail,
        attempts=tuple(observed.attempts),
        requests_reserved=budget.requests,
        network_failures=budget.network_failures,
        corrections=budget.corrections,
        total_seconds=monotonic() - started,
        request_seconds=sum(item.elapsed_seconds for item in observed.attempts),
    )
