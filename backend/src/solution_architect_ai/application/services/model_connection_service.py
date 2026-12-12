from collections.abc import AsyncIterator
from typing import ClassVar
from uuid import uuid4

from pydantic import BaseModel, ConfigDict

from solution_architect_ai.application.errors.chat_errors import Conflict, GenerationFailure
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.workflows.generation_runtime import (
    GenerationRuntime,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.model_connection import (
    CheckModel,
    ModelCheckResult,
    ModelConnection,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.chat_models import Chunk
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.chat_protocols import LLM
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    ResponseDecoder,
    StructuredModel,
)
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.domain.runs import RunErrorCode


class DiagnosticAnswer(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid", strict=True)
    count: int


class ModelConnectionService:
    def __init__(
        self,
        connection: ModelConnection,
        profile: ModelProfile,
        chat: LLM,
        structured: StructuredModel,
        decoder: ResponseDecoder,
        runtime: GenerationRuntime,
    ) -> None:
        self.connection: ModelConnection = connection
        self.profile: ModelProfile = profile
        self.chat: LLM = chat
        self.structured: StructuredModel = structured
        self.decoder: ResponseDecoder = decoder
        self.runtime: GenerationRuntime = runtime

    async def check(self, command: CheckModel) -> ModelCheckResult:
        if (command.model, command.endpoint, command.config_digest) != (
            self.connection.model,
            self.connection.endpoint,
            self.connection.config_digest,
        ):
            raise Conflict("model_configuration_changed")
        # No metadata, document context, journal writes, SDK retries or correction retries.
        try:
            await self.runtime.execution.run(self._chat, timeout=60)
        except (GenerationFailure, TimeoutError) as error:
            return ModelCheckResult(
                chat_ok=False, structured_ok=False, requests=1, error=diagnostic_error(error)
            )
        try:
            await self.runtime.execution.run(self._structured, timeout=60)
        except (GenerationFailure, TimeoutError) as error:
            return ModelCheckResult(
                chat_ok=True, structured_ok=False, requests=2, error=diagnostic_error(error)
            )
        return ModelCheckResult(chat_ok=True, structured_ok=True, requests=2)

    async def _chat(self) -> None:
        async with self.runtime.capacity.hold():
            chunks: AsyncIterator[Chunk]
            async with self.chat.stream(
                [
                    MessageView(
                        id=uuid4(),
                        role=MessageRole.USER,
                        content="Reply with exactly: OK",
                        position=0,
                        incomplete=False,
                    ),
                ]
            ) as chunks:
                await verify_chat_probe(chunks)

    async def _structured(self) -> None:
        async with self.runtime.capacity.hold():
            response: StructuredResponse[DiagnosticAnswer] = await self.structured.invoke(
                StructuredRequest(
                    messages=(StructuredMessage(MessageRole.USER, 'Return JSON: {"count": 7}'),),
                    profile=self.profile,
                ),
                DiagnosticAnswer,
            )
            if self.decoder.decode(response, DiagnosticAnswer).count != 7:
                raise GenerationFailure(RunErrorCode.LLM_INVALID_RESPONSE)


def diagnostic_error(error: GenerationFailure | TimeoutError) -> str:
    if isinstance(error, TimeoutError):
        return "timeout"
    if isinstance(error, StructuredGenerationFailure):
        return error.reason.value
    return error.code.value


async def verify_chat_probe(chunks: AsyncIterator[Chunk]) -> None:
    text: str = ""
    finish: str | None = None
    chunk: Chunk
    async for chunk in chunks:
        text += chunk.text
        if len(text) > 1000:
            raise GenerationFailure(RunErrorCode.LLM_INVALID_RESPONSE)
        finish = probe_finish_reason(chunk, finish)
    if text.strip() != "OK" or finish != "stop":
        raise GenerationFailure(RunErrorCode.LLM_INVALID_RESPONSE)


def probe_finish_reason(chunk: Chunk, previous: str | None) -> str | None:
    if previous is not None and chunk.text:
        raise GenerationFailure(RunErrorCode.LLM_INVALID_RESPONSE)
    if chunk.finish not in (None, "stop"):
        raise GenerationFailure(RunErrorCode.LLM_INVALID_RESPONSE)
    return chunk.finish or previous
