import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from time import monotonic
from typing import Final

from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import (
    ContextSize,
    StructuredContextTooLarge,
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.correction import correction_feedback
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    correction_response_data,
    render_messages,
    token_messages,
)
from solution_architect_ai.application.internal.validation.structured_response_validator import (
    validate_value,
)
from solution_architect_ai.application.internal.workflows.design_diagnostics import (
    AttemptTiming,
    measure_attempt,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import TokenCounter
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    ExecutionCancelled,
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.retry_protocols import RetryExecutor
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    ResponseDecoder,
    StructuredModel,
)
from solution_architect_ai.domain.messages import MessageRole

logger: Final[logging.Logger] = logging.getLogger(__name__)
_CORRECTABLE: Final[frozenset[StructuredErrorCode]] = frozenset(
    {
        StructuredErrorCode.JSON_INVALID,
        StructuredErrorCode.SCHEMA_INVALID,
        StructuredErrorCode.EVIDENCE_INVALID,
    }
)


@dataclass
class CorrectionContext:
    original_request: StructuredRequest
    last_response: str | None = None


class StructuredOutputGenerator:
    def __init__(
        self,
        structured_model: StructuredModel,
        generation_policy: GenerationPolicy,
        token_counter: TokenCounter,
        retry_executor: RetryExecutor,
        technical_execution: TechnicalExecution,
        response_decoder: ResponseDecoder,
    ) -> None:
        self.structured_model: StructuredModel = structured_model
        self.generation_policy: GenerationPolicy = generation_policy
        self.token_counter: TokenCounter = token_counter
        self.retry_executor: RetryExecutor = retry_executor
        self.technical_execution: TechnicalExecution = technical_execution
        self.response_decoder: ResponseDecoder = response_decoder

    async def check_context(self, request: StructuredRequest, schema: type[BaseModel]) -> None:
        rendered: tuple[StructuredMessage, ...] = render_messages(
            request, schema, include_native_schema=True
        )
        estimate: int = await self.technical_execution.run_sync(
            partial(self.token_counter.count, token_messages(rendered))
        )
        available: int = request.profile.input_budget
        if estimate > available or request.retain_last_response:
            logger.info(
                "structured_input schema=%s estimated=%s available=%s",
                schema.__name__,
                estimate,
                available,
            )
        if estimate > available:
            raise StructuredContextTooLarge(ContextSize(available, estimate))

    async def generate[T: BaseModel](
        self,
        request: StructuredRequest,
        schema: type[T],
        budget: ExecutionBudget,
        *,
        validator: Callable[[T], None] | None = None,
    ) -> T:
        budget.check()
        messages: list[StructuredMessage] = list(request.messages)
        correction: CorrectionContext = CorrectionContext(request)
        check_correction_guidance(request)
        generation_policy: GenerationPolicy = replace(
            self.generation_policy,
            retries=budget.network_retries + budget.correction_retries,
            requests=budget.max_total_requests,
        )
        try:
            return await self.technical_execution.run(
                partial(
                    self.retry_executor.run,
                    partial(self._invoke_once, schema, budget, validator, messages, correction),
                    generation_policy.retry_settings(),
                    partial(self.can_retry, budget, messages, correction),
                ),
                deadline=budget.deadline,
                cancellation=budget.cancellation,
            )
        except TimeoutError:
            raise StructuredGenerationFailure(StructuredErrorCode.DEADLINE_EXCEEDED) from None
        except ExecutionCancelled:
            raise StructuredGenerationFailure(StructuredErrorCode.CANCELLED) from None
        except StructuredGenerationFailure as error:
            if (
                error.retryable
                and budget.requests >= budget.max_total_requests
                and self.remaining_retries(budget, error) > 0
            ):
                raise error.exhausted() from None
            raise

    async def _invoke_once[T: BaseModel](
        self,
        schema: type[T],
        budget: ExecutionBudget,
        validator: Callable[[T], None] | None,
        messages: list[StructuredMessage],
        correction: CorrectionContext,
    ) -> T:
        current: StructuredRequest = replace(correction.original_request, messages=tuple(messages))
        await self.check_context(current, schema)
        await budget.reserve()
        budget.check()
        timing: AttemptTiming
        with measure_attempt(budget, schema) as timing:
            response: StructuredResponse[T] = await self._request(
                current, schema, budget.request_timeout
            )
            budget.check()
            received: float = monotonic()
            # An adapter can return during cancellation instead of propagating the timeout.
            if received - timing.started >= budget.request_timeout:
                raise StructuredGenerationFailure(StructuredErrorCode.TIMEOUT, retryable=True)
            timing.validation_started = received
            timing.input_tokens = response.input_tokens
            timing.output_tokens = response.output_tokens
            correction.last_response = response.text
            value: T = validate_value(self.response_decoder.decode(response, schema), validator)
            # Synchronous decoding and contract checks cannot be preempted by the async timer.
            budget.check()
            return value

    async def _request[T: BaseModel](
        self, current: StructuredRequest, schema: type[T], request_timeout: float
    ) -> StructuredResponse[T]:
        try:
            return await self.technical_execution.run(
                partial(self.structured_model.invoke, current, schema),
                timeout=request_timeout,
            )
        except TimeoutError:
            raise StructuredGenerationFailure(StructuredErrorCode.TIMEOUT, retryable=True) from None

    async def can_retry(
        self,
        budget: ExecutionBudget,
        messages: list[StructuredMessage],
        correction: CorrectionContext,
        error: BaseException,
    ) -> bool:
        budget.check()
        if not isinstance(error, StructuredGenerationFailure) or not error.retryable:
            return False
        correctable: bool = error.reason in _CORRECTABLE
        if self.remaining_retries(budget, error) <= 0:
            return False
        if budget.requests >= budget.max_total_requests:
            raise error.exhausted() from None
        if correctable:
            budget.corrections += 1
            append_correction(messages, correction, error)
        else:
            budget.network_failures += 1
        await budget.observe()
        return True

    @staticmethod
    def remaining_retries(budget: ExecutionBudget, error: StructuredGenerationFailure) -> int:
        return (
            budget.correction_retries - budget.corrections
            if error.reason in _CORRECTABLE
            else budget.network_retries - budget.network_failures
        )


def check_correction_guidance(request: StructuredRequest) -> None:
    if request.correction_guidance is not None and len(request.correction_guidance) > 200:
        raise ValueError("Correction guidance exceeds 200 characters")


def append_correction(
    messages: list[StructuredMessage],
    correction: CorrectionContext,
    error: StructuredGenerationFailure,
) -> None:
    feedback: str = correction_feedback(correction.original_request, error.reason, error.diagnostic)
    if correction.original_request.retain_last_response and correction.last_response is not None:
        messages[:] = correction.original_request.messages
        messages.append(correction_response_data(correction.last_response))
    messages.append(StructuredMessage(MessageRole.USER, feedback))
