"""Sequential, resumable opt-in Gemini probes of predeclared isolated variants."""

import asyncio
import json
from pathlib import Path
from time import time
from typing import Final

from pydantic import BaseModel, JsonValue, TypeAdapter

from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    CorrectionContext,
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from tools.design_evaluation.reliability_variants import (
    compact_schema,
    google_schema,
)

JSON: Final[TypeAdapter[JsonValue]] = TypeAdapter(JsonValue)


def read_ledger(path: Path) -> JsonValue:
    return JSON.validate_json(path.read_text()) if path.exists() else {}


class ServingResponse(DesignResponse):
    @classmethod
    def model_json_schema(cls, *_args: object, **_kwargs: object) -> dict[str, JsonValue]:
        # Used only as a serving contract, never as a substitute for internal validation.
        value: JsonValue = compact_schema(JSON.validate_python(DesignResponse.model_json_schema()))
        assert isinstance(value, dict)
        return value


class NativeServingResponse(ServingResponse):
    @classmethod
    def model_json_schema(cls, *_args: object, **_kwargs: object) -> dict[str, JsonValue]:
        value: dict[str, JsonValue] = ServingResponse.model_json_schema()
        value["title"] = "DesignResponse"
        return value


class GoogleServingResponse(NativeServingResponse):
    @classmethod
    def model_json_schema(cls, *_args: object, **_kwargs: object) -> dict[str, JsonValue]:
        value: JsonValue = google_schema(NativeServingResponse.model_json_schema())
        assert isinstance(value, dict)
        return value


class PacedModel:
    def __init__(self, adapter: LangChainStructuredModel, ledger: Path) -> None:
        self.adapter: LangChainStructuredModel = adapter
        self.ledger: Path = ledger
        self.last_text: str | None = None
        self.retry_after: float | None = None

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        raw: JsonValue = await asyncio.to_thread(read_ledger, self.ledger)
        if not isinstance(raw, dict):
            raise ValueError("Invalid call ledger")
        state: dict[str, JsonValue] = raw
        calls: JsonValue = state.get("calls", 0)
        previous: JsonValue = state.get("last_started", 0)
        if not isinstance(calls, int) or not isinstance(previous, (int, float)):
            raise ValueError("Invalid call ledger")
        if calls >= 110:
            raise ValueError("Session call cap reached")
        await asyncio.sleep(max(0, 12 - (time() - previous)))
        await asyncio.to_thread(
            self.ledger.write_text, json.dumps({"calls": calls + 1, "last_started": time()})
        )
        self.last_text = None
        try:
            result: StructuredResponse[T] = await self.adapter.invoke(request, schema)
            self.last_text = result.text
            return result
        except StructuredGenerationFailure as error:
            self.retry_after = error.retry_after
            raise


class CorrectionProbe(StructuredOutputGenerator):
    variant: str
    model_trace: PacedModel
    base_messages: tuple[StructuredMessage, ...]

    async def can_retry(
        self,
        budget: ExecutionBudget,
        messages: list[StructuredMessage],
        correction: CorrectionContext,
        error: BaseException,
    ) -> bool:
        retry: bool = await super().can_retry(budget, messages, correction, error)
        if retry and self.variant in {"A1", "B1"}:
            feedback: str = (
                messages[-1].content
                + " Preserve all other correct fields and their types. Return the corrected full object."
            )
            messages[:] = self.base_messages
            if self.variant == "B1" and self.model_trace.last_text is not None:
                previous: str = self.model_trace.last_text
                messages.append(
                    StructuredMessage(
                        MessageRole.USER,
                        json.dumps(
                            {
                                "untrusted_previous_response": previous[:12000],
                                "truncated": len(previous) > 12000,
                            },
                            ensure_ascii=False,
                        ),
                    )
                )
            messages.append(StructuredMessage(MessageRole.USER, feedback))
        return retry
