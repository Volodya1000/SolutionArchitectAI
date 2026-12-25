import asyncio
import logging
from collections import deque
from time import monotonic
from typing import ClassVar
from uuid import uuid4

import pytest
from pydantic import BaseModel, ConfigDict

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.conflict_assessment_models import (
    ConflictAssessmentVerdict,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    BudgetUsage,
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    StructuredModel,
)
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.llm.response_decoder import (
    PydanticResponseDecoder,
    decode_response,
)
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor


class Answer(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    count: int


class ContentLengthCounter:
    def count(self, messages: list[MessageView]) -> int:
        return sum(len(message.content) for message in messages)


class ScriptedModel:
    def __init__(
        self, responses: list[str | StructuredGenerationFailure], pause: float = 0
    ) -> None:
        self.responses: deque[str | StructuredGenerationFailure] = deque(responses)
        self.requests: list[StructuredRequest] = []
        self.pause: float = pause
        self.started: asyncio.Event = asyncio.Event()
        self.closed: bool = False

    async def wait_for_start(self, task: asyncio.Task[Answer]) -> None:
        try:
            await asyncio.wait_for(self.started.wait(), timeout=1)
        except TimeoutError:
            if task.done():
                task.result()
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
            raise

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        self.requests.append(request)
        self.started.set()
        try:
            if self.pause:
                await asyncio.sleep(self.pause)
            response: str | StructuredGenerationFailure = self.responses.popleft()
            if isinstance(response, StructuredGenerationFailure):
                raise response
            return StructuredResponse(text=response, finish_reason="stop")
        finally:
            self.closed = True


def structured_request() -> StructuredRequest:
    return StructuredRequest(
        messages=(StructuredMessage(role=MessageRole.USER, content="Read the source."),),
        profile=ModelProfile("test", StructuredMode.JSON_TEXT, 4096, 512),
    )


def policy() -> GenerationPolicy:
    return GenerationPolicy(1, 60, 6, 8, 0, 3500, backoff_max=0, jitter=0)


def generation_for(model: StructuredModel) -> StructuredOutputGenerator:
    return StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )


def budget(*, requests: int = 4, network: int = 1, corrections: int = 1) -> ExecutionBudget:
    return ExecutionBudget(
        max_total_requests=requests,
        deadline=monotonic() + 10,
        request_timeout=5,
        network_retries=network,
        correction_retries=corrections,
    )


@pytest.mark.anyio
async def test_evidence_repair_names_the_field_and_reason_without_echoing_source() -> None:
    model: ScriptedModel = ScriptedModel(['{"count":1}', '{"count":2}'])
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )

    def evidence_validator(value: Answer) -> None:
        if value.count == 1:
            raise EvidenceValidationFailure(
                "requirements.0.evidence.0.quote", "quote_not_in_context"
            )

    execution: ExecutionBudget = budget()
    assert (
        await generator.generate(
            structured_request(), Answer, execution, validator=evidence_validator
        )
    ).count == 2
    assert execution.requests == 2
    feedback: str = model.requests[1].messages[-1].content
    assert "requirements.0.evidence.0.quote: quote_not_in_context" in feedback


@pytest.mark.anyio
async def test_strict_schema_repair_keeps_model_and_mode_and_reports_no_source_content() -> None:
    model: ScriptedModel = ScriptedModel(['{"count":"sensitive source value"}', '{"count":2}'])
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )
    execution: ExecutionBudget = budget()
    result: Answer = await generator.generate(structured_request(), Answer, execution)
    assert result.count == 2
    assert execution.requests == 2
    assert execution.corrections == 1
    assert model.requests[1].profile == model.requests[0].profile
    feedback: str = model.requests[1].messages[-1].content
    assert "sensitive source value" not in feedback
    assert "count" in feedback
    assert "int_type" in feedback


@pytest.mark.anyio
async def test_mixed_network_and_json_retries_share_one_budget_across_generate_calls() -> None:
    model: ScriptedModel = ScriptedModel(
        [
            StructuredGenerationFailure(StructuredErrorCode.CONNECTION, retryable=True),
            "invalid",
            '{"count":2}',
        ]
    )
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )
    execution: ExecutionBudget = budget(requests=3)
    result: Answer = await generator.generate(structured_request(), Answer, execution)
    assert result.count == 2
    assert execution.requests == 3
    with pytest.raises(StructuredGenerationFailure) as error:
        await generator.generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.BUDGET_EXHAUSTED
    assert len(model.requests) == 3


@pytest.mark.anyio
async def test_zero_correction_retries_never_accepts_invalid_json_or_coerces_types() -> None:
    model: ScriptedModel = ScriptedModel(['{"count":"2"}'])
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    )
    with pytest.raises(StructuredGenerationFailure) as error:
        await generator.generate(structured_request(), Answer, budget(corrections=0))
    assert error.value.reason == StructuredErrorCode.SCHEMA_INVALID
    assert len(model.requests) == 1


@pytest.mark.parametrize(
    ("text", "field_path", "error_type"),
    [
        (
            '{"questions":[{"gap_key":"date","text":"Which date?",'
            '"basis":"unspecified","dependent_decision":"date validation",'
            '"blocking":"private response value","requirement_ids":["r0"],'
            '"evidence":[{"fragment_id":"f0","quote":"private source quote"}]}]}',
            "questions.0.blocking",
            "bool_type",
        ),
        ('{"questions":[],"private_credential_field":"private value"}', "field", "extra_forbidden"),
    ],
)
def test_schema_failure_logs_only_declared_field_path_and_error_type(
    text: str, field_path: str, error_type: str, caplog: pytest.LogCaptureFixture
) -> None:
    with pytest.raises(StructuredGenerationFailure) as raised:
        decode_response(StructuredResponse(text=text, finish_reason="stop"), ClarificationSet)

    assert raised.value.reason == StructuredErrorCode.SCHEMA_INVALID
    assert caplog.messages == [
        "structured_schema_validation_failed schema=ClarificationSet "
        f"field={field_path} error_type={error_type}"
    ]
    assert "private" not in caplog.text


def test_conflict_schema_invariant_logs_no_reason_or_validation_message(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with pytest.raises(StructuredGenerationFailure) as raised:
        decode_response(
            StructuredResponse(
                text='{"status":"refuted","reason":"private reason","evidence":[]}',
                finish_reason="stop",
            ),
            ConflictAssessmentVerdict,
        )

    assert raised.value.reason == StructuredErrorCode.SCHEMA_INVALID
    assert caplog.messages == [
        "structured_schema_validation_failed schema=ConflictAssessmentVerdict "
        "field=$ error_type=value_error"
    ]
    assert "private" not in caplog.text
    assert "resolving source statement" not in caplog.text


@pytest.mark.anyio
async def test_cancelled_budget_never_starts_a_request() -> None:
    model: ScriptedModel = ScriptedModel(['{"count":2}'])
    execution: ExecutionBudget = budget()
    execution.cancellation = asyncio.Event()
    execution.cancellation.set()
    with pytest.raises(StructuredGenerationFailure) as error:
        await StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.CANCELLED
    assert not model.requests


@pytest.mark.parametrize(
    "text",
    [
        '{"count":1,"count":2}',
        '{"count":NaN}',
        '{"count":Infinity}',
        '{"count":1e400}',
        '{"count":-1e400}',
    ],
)
def test_json_must_not_contain_duplicate_keys_or_non_json_numbers(text: str) -> None:
    with pytest.raises(StructuredGenerationFailure) as error:
        decode_response(StructuredResponse(text=text, finish_reason="stop"), Answer)
    assert error.value.reason == StructuredErrorCode.JSON_INVALID


@pytest.mark.anyio
async def test_cancellation_event_closes_in_flight_request_without_retry() -> None:
    model: ScriptedModel = ScriptedModel(['{"count":2}'], pause=5)
    execution: ExecutionBudget = budget()
    execution.cancellation = asyncio.Event()
    task: asyncio.Task[Answer] = asyncio.create_task(
        StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    )
    await model.wait_for_start(task)
    execution.cancellation.set()
    with pytest.raises(StructuredGenerationFailure) as error:
        await asyncio.wait_for(task, timeout=1)
    assert error.value.reason == StructuredErrorCode.CANCELLED
    assert execution.requests == 1
    assert model.closed


@pytest.mark.anyio
async def test_overall_deadline_includes_rate_limit_backoff() -> None:
    model: ScriptedModel = ScriptedModel(
        [
            StructuredGenerationFailure(
                StructuredErrorCode.RATE_LIMITED, retryable=True, retry_after=10
            )
        ]
    )
    execution: ExecutionBudget = budget()
    execution.deadline = monotonic() + 0.02
    with pytest.raises(StructuredGenerationFailure) as error:
        await StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.DEADLINE_EXCEEDED
    assert execution.requests == 1


@pytest.mark.anyio
async def test_per_request_timeout_is_typed_and_closes_upstream() -> None:
    model: ScriptedModel = ScriptedModel(['{"count":2}'], pause=5)
    execution: ExecutionBudget = budget(requests=1, network=0)
    execution.request_timeout = 0.01
    with pytest.raises(StructuredGenerationFailure) as error:
        await StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.TIMEOUT
    assert model.closed


class LateResponseModel:
    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return StructuredResponse(text='{"count":2}', finish_reason="stop")
        raise AssertionError("A cancelled request was expected")


@pytest.mark.anyio
async def test_request_timeout_rejects_a_late_response_even_if_the_adapter_returns_it() -> None:
    execution: ExecutionBudget = budget(network=0)
    execution.request_timeout = 0.01
    generator: StructuredOutputGenerator = generation_for(LateResponseModel())
    with pytest.raises(StructuredGenerationFailure) as failed:
        await generator.generate(structured_request(), Answer, execution)
    assert failed.value.reason == StructuredErrorCode.TIMEOUT
    assert execution.requests == 1


@pytest.mark.anyio
async def test_budget_is_persisted_before_adapter_and_restorable_without_reset() -> None:
    observed: list[BudgetUsage] = []
    model: ScriptedModel = ScriptedModel(['{"count":2}'])

    async def persist(usage: BudgetUsage) -> None:
        assert not model.requests
        observed.append(usage)

    execution: ExecutionBudget = budget(requests=3)
    execution.requests = 2
    execution.on_usage = persist
    await StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(),
        response_decoder=PydanticResponseDecoder(),
    ).generate(structured_request(), Answer, execution)
    assert observed == [BudgetUsage(3, 0, 0)]
    with pytest.raises(StructuredGenerationFailure) as error:
        await StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.BUDGET_EXHAUSTED


@pytest.mark.parametrize(
    ("response", "reason"),
    [
        (StructuredResponse[Answer]("", "stop"), StructuredErrorCode.EMPTY_RESPONSE),
        (StructuredResponse[Answer](" ", "stop"), StructuredErrorCode.EMPTY_RESPONSE),
        (StructuredResponse[Answer]('{"count":', "length"), StructuredErrorCode.TRUNCATED_RESPONSE),
        (
            StructuredResponse[Answer]('{"count":2}', "length"),
            StructuredErrorCode.TRUNCATED_RESPONSE,
        ),
        (StructuredResponse[Answer]('{"count":2}', None), StructuredErrorCode.INVALID_RESPONSE),
        (
            StructuredResponse[Answer]('{"count":2}', "tool_calls"),
            StructuredErrorCode.INVALID_RESPONSE,
        ),
        (StructuredResponse[Answer]("refusal", "stop", refused=True), StructuredErrorCode.REFUSAL),
    ],
)
def test_partial_empty_or_refused_responses_never_become_results(
    response: StructuredResponse[Answer], reason: StructuredErrorCode
) -> None:
    with pytest.raises(StructuredGenerationFailure) as error:
        decode_response(response, Answer)
    assert error.value.reason == reason


@pytest.mark.anyio
async def test_direct_task_cancellation_propagates_and_closes_upstream(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    model: ScriptedModel = ScriptedModel(['{"count":2}'], pause=5)
    execution: ExecutionBudget = budget()
    execution.proposal_id = uuid4()
    task: asyncio.Task[Answer] = asyncio.create_task(
        generation_for(model).generate(structured_request(), Answer, execution)
    )
    await model.wait_for_start(task)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert model.closed
    attempts: list[str] = [line for line in caplog.messages if "proposal_attempt" in line]
    assert len(attempts) == 1
    assert "reason=cancelled" in attempts[0]
    assert "stage=request" in attempts[0]
    assert "attempt=1" in attempts[0]


@pytest.mark.anyio
async def test_deadline_during_request_is_not_reported_as_a_success_or_transport_timeout(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    execution: ExecutionBudget = budget()
    execution.proposal_id = uuid4()
    model: ScriptedModel = ScriptedModel(['{"count":2}'], pause=5)
    generator: StructuredOutputGenerator = generation_for(model)
    execution.deadline = monotonic() + 0.2
    with pytest.raises(StructuredGenerationFailure) as failed:
        await generator.generate(structured_request(), Answer, execution)
    assert failed.value.reason == StructuredErrorCode.DEADLINE_EXCEEDED
    assert model.closed
    assert len(model.requests) == execution.requests == 1
    attempts: list[str] = [line for line in caplog.messages if "proposal_attempt" in line]
    assert len(attempts) == 1
    assert "reason=deadline_exceeded" in attempts[0]
    assert "stage=request" in attempts[0]


@pytest.mark.anyio
async def test_validation_cannot_release_a_response_past_the_deadline(
    caplog: pytest.LogCaptureFixture,
) -> None:
    execution: ExecutionBudget = budget()
    execution.proposal_id = uuid4()
    model: ScriptedModel = ScriptedModel(['{"count":2}'])
    generator: StructuredOutputGenerator = generation_for(model)

    def expire_during_validation(_value: Answer) -> None:
        # Validation is synchronous and the event loop cannot fire its timer until it returns.
        execution.deadline = monotonic()

    with pytest.raises(StructuredGenerationFailure) as failed:
        await generator.generate(
            structured_request(), Answer, execution, validator=expire_during_validation
        )
    assert failed.value.reason == StructuredErrorCode.DEADLINE_EXCEEDED
    assert len(model.requests) == execution.requests == 1
    attempts: list[str] = [line for line in caplog.messages if "proposal_attempt" in line]
    assert len(attempts) == 1
    assert "reason=deadline_exceeded" in attempts[0]
    assert "stage=validation" in attempts[0]


@pytest.mark.anyio
async def test_exhausted_class_retry_counter_is_restored() -> None:
    model: ScriptedModel = ScriptedModel(
        [StructuredGenerationFailure(StructuredErrorCode.CONNECTION, retryable=True)]
    )
    execution: ExecutionBudget = budget()
    execution.requests = 1
    execution.network_failures = 1
    with pytest.raises(StructuredGenerationFailure) as error:
        await StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.CONNECTION
    assert execution.requests == 2
    assert len(model.requests) == 1


@pytest.mark.anyio
async def test_error_class_change_cannot_reset_global_request_cap() -> None:
    model: ScriptedModel = ScriptedModel(
        [StructuredGenerationFailure(StructuredErrorCode.CONNECTION, retryable=True), "invalid"]
    )
    execution: ExecutionBudget = budget(requests=2)
    with pytest.raises(StructuredGenerationFailure) as error:
        await StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.BUDGET_EXHAUSTED
    assert len(model.requests) == 2


@pytest.mark.anyio
async def test_expired_deadline_never_starts_generation() -> None:
    model: ScriptedModel = ScriptedModel(['{"count":2}'])
    execution: ExecutionBudget = budget()
    execution.deadline = monotonic() - 1
    with pytest.raises(StructuredGenerationFailure) as error:
        await StructuredOutputGenerator(
            model,
            policy(),
            ContentLengthCounter(),
            retry_executor=TenacityRetryExecutor(),
            technical_execution=AsyncioTechnicalExecution(),
            response_decoder=PydanticResponseDecoder(),
        ).generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.DEADLINE_EXCEEDED
    assert not model.requests


@pytest.mark.anyio
async def test_request_cap_does_not_persist_a_correction_that_cannot_be_sent() -> None:
    observed: list[BudgetUsage] = []
    model: ScriptedModel = ScriptedModel(["invalid"])
    execution: ExecutionBudget = budget(requests=1, network=0, corrections=1)

    async def observe(usage: BudgetUsage) -> None:
        observed.append(usage)

    execution.on_usage = observe
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    with pytest.raises(StructuredGenerationFailure) as error:
        await generator.generate(structured_request(), Answer, execution)
    assert error.value.reason == StructuredErrorCode.BUDGET_EXHAUSTED
    assert observed == [BudgetUsage(1, 0, 0)]
    assert error.value.safe_detail == "json_invalid"
    assert execution.corrections == 0
    assert len(model.requests) == 1


@pytest.mark.anyio
async def test_proposal_records_safe_causes_even_when_the_request_cap_wins(
    caplog: pytest.LogCaptureFixture,
) -> None:
    execution: ExecutionBudget = budget(requests=2, corrections=2)
    execution.proposal_id = uuid4()
    model: ScriptedModel = ScriptedModel(['{"count":"private"}', '{"count":1}'])
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        model,
        policy(),
        ContentLengthCounter(),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )

    def reject(_value: Answer) -> None:
        raise EvidenceValidationFailure("private_key", "private text", rule="dataset_fields")

    with pytest.raises(StructuredGenerationFailure) as failure:
        await generator.generate(structured_request(), Answer, execution, validator=reject)

    assert failure.value.reason == StructuredErrorCode.BUDGET_EXHAUSTED
    assert failure.value.safe_detail == "evidence_invalid dataset_fields"
    attempts: list[str] = [line for line in caplog.messages if "proposal_attempt" in line]
    assert len(attempts) == 2
    assert all(str(execution.proposal_id) in line for line in attempts)
    assert "attempt=1" in attempts[0]
    assert "schema_invalid count: int_type" in attempts[0]
    assert "attempt=2" in attempts[1]
    assert "evidence_invalid dataset_fields" in attempts[1]
    assert all("stage=validation" in line for line in attempts)
    assert all("request_ms=" in line and "validation_ms=" in line for line in attempts)
    assert "private" not in caplog.text


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ('{"count":"2"}', StructuredErrorCode.SCHEMA_INVALID),
        ('{"count":1,"count":2}', StructuredErrorCode.JSON_INVALID),
    ],
)
def test_provider_parsed_value_cannot_bypass_strict_raw_response_validation(
    text: str, reason: StructuredErrorCode
) -> None:
    response: StructuredResponse[Answer] = StructuredResponse(text, "stop", parsed=Answer(count=2))
    with pytest.raises(StructuredGenerationFailure) as error:
        PydanticResponseDecoder().decode(response, Answer)
    assert error.value.reason == reason
