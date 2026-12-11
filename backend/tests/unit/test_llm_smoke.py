from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.models.inbound.chat_dto import MessageView, ModelStatus
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.application.models.outbound.chat_models import Chunk
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from tools.llm_smoke import Answer, diagnostic_settings, minimal, streaming, structured


class StreamingModel:
    def __init__(self, chunks: tuple[Chunk, ...], fail: bool = False) -> None:
        self.chunks: tuple[Chunk, ...] = chunks
        self.fail: bool = fail
        self.closed: bool = False

    async def status(self) -> ModelStatus:
        return ModelStatus(model="fake", available=True)

    async def generate(self) -> AsyncGenerator[Chunk]:
        chunk: Chunk
        for chunk in self.chunks:
            yield chunk
        if self.fail:
            raise ConnectionError("Connection lost after expected text")

    @asynccontextmanager
    async def stream(self, _messages: list[MessageView]) -> AsyncGenerator[AsyncIterator[Chunk]]:
        try:
            yield self.generate()
        finally:
            self.closed = True


@pytest.mark.anyio
@pytest.mark.parametrize(
    "chunks",
    [
        (Chunk("OK", "stop"),),
        (Chunk("O"), Chunk("K"), Chunk(finish="stop")),
        (Chunk("OK"), Chunk(finish="stop"), Chunk()),
    ],
)
async def test_streaming_requires_complete_success(
    chunks: tuple[Chunk, ...], capsys: pytest.CaptureFixture[str]
) -> None:
    model: StreamingModel = StreamingModel(chunks)
    await streaming(model)
    assert model.closed
    assert '"check": "langchain_streaming"' in capsys.readouterr().out


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("chunks", "fail"),
    [
        ((Chunk("OK", "length"),), False),
        ((Chunk("OK"),), False),
        ((Chunk("O", "stop"),), False),
        ((Chunk("I cannot answer", "stop"),), False),
        ((Chunk("OK", "content_filter"),), False),
        ((Chunk("OK", "stop"), Chunk(finish="length")), False),
        ((Chunk("OK", "stop"),), True),
        ((Chunk("O", "stop"), Chunk("K")), False),
        ((), False),
    ],
)
async def test_streaming_rejects_incomplete_refused_or_failed_responses(
    chunks: tuple[Chunk, ...], fail: bool, capsys: pytest.CaptureFixture[str]
) -> None:
    model: StreamingModel = StreamingModel(chunks, fail)
    with pytest.raises((RuntimeError, ConnectionError)):
        await streaming(model)
    assert model.closed
    assert capsys.readouterr().out == ""


@pytest.mark.anyio
@pytest.mark.parametrize(
    "body",
    [
        '{"choices":[{"message":{"content":"OK"},"finish_reason":"stop"}]}',
        '{"choices":[{"message":{"content":"OK","refusal":null},"finish_reason":"stop"}]}',
    ],
)
async def test_minimal_accepts_valid_typed_response(
    tmp_path: Path, body: str, capsys: pytest.CaptureFixture[str]
) -> None:
    def respond(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with httpx.Client() as synchronous:
            await minimal(
                LLMHttpClients(synchronous, client), Settings(config_root=tmp_path, mode="test")
            )
    assert '"check": "minimal_httpx"' in capsys.readouterr().out


@pytest.mark.anyio
@pytest.mark.parametrize(
    "body",
    [
        "not JSON",
        "{}",
        '{"choices":[]}',
        '{"choices":"invalid"}',
        '{"choices":[{"message":{},"finish_reason":"stop"}]}',
        '{"choices":[{"message":{"content":17},"finish_reason":"stop"}]}',
        '{"choices":[{"message":{"content":"OK"}}]}',
        '{"choices":[{"message":{"content":"OK"},"finish_reason":"length"}]}',
        '{"choices":[{"message":{"content":"OK","refusal":"refused"},"finish_reason":"stop"}]}',
        '{"choices":[{"message":{"content":"partial"},"finish_reason":"stop"}]}',
    ],
)
async def test_minimal_rejects_invalid_external_response(
    tmp_path: Path, body: str, capsys: pytest.CaptureFixture[str]
) -> None:
    def respond(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        with httpx.Client() as synchronous, pytest.raises(RuntimeError, match="Minimal response"):
            await minimal(
                LLMHttpClients(synchronous, client), Settings(config_root=tmp_path, mode="test")
            )
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    ("output", "service", "expected"), [(32, 8, 32), (512, 256, 384), (8192, 256, 384)]
)
def test_diagnostic_budget_respects_configured_profile(
    tmp_path: Path, output: int, service: int, expected: int
) -> None:
    original: Settings = Settings(config_root=tmp_path, mode="test")
    original.llm.context_window = 16384
    original.llm.output_limit = output
    original.llm.service_tokens = service
    diagnostic: Settings = diagnostic_settings(original)
    assert diagnostic.llm.output_limit == expected
    assert diagnostic.llm.service_tokens == service
    assert original.llm.output_limit == output


def test_diagnostic_rejects_profile_without_input_budget(tmp_path: Path) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    settings.llm.context_window = 512
    settings.llm.output_limit = 300
    settings.llm.service_tokens = 256
    with pytest.raises(ValueError, match="input budget"):
        diagnostic_settings(settings)


class StructuredModelStub:
    def __init__(self, finish: str = "stop") -> None:
        self.finish: str = finish
        self.requests: list[StructuredRequest] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        assert schema is Answer
        self.requests.append(request)
        return StructuredResponse(text='{"count":7}', finish_reason=self.finish)


@pytest.mark.anyio
async def test_structured_smoke_uses_public_contract_and_configured_limits(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings: Settings = diagnostic_settings(Settings(config_root=tmp_path, mode="test"))
    model: StructuredModelStub = StructuredModelStub()
    await structured(model, PydanticResponseDecoder(), settings)
    assert [request.profile.mode for request in model.requests] == [
        StructuredMode.NATIVE_JSON_SCHEMA,
        StructuredMode.JSON_TEXT,
    ]
    assert all(
        request.profile.output_limit == 384
        and request.profile.service_tokens == 256
        and request.profile.context_window == 4096
        for request in model.requests
    )
    assert len(capsys.readouterr().out.splitlines()) == 2


@pytest.mark.anyio
async def test_structured_smoke_does_not_report_truncated_json_as_success(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    settings: Settings = diagnostic_settings(Settings(config_root=tmp_path, mode="test"))
    with pytest.raises(StructuredGenerationFailure):
        await structured(StructuredModelStub("length"), PydanticResponseDecoder(), settings)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("output", [128, 256])
def test_diagnostic_rejects_profile_without_output_after_service_reserve(
    tmp_path: Path, output: int
) -> None:
    settings: Settings = Settings(config_root=tmp_path, mode="test")
    settings.llm.output_limit = output
    with pytest.raises(ValueError, match="budget"):
        diagnostic_settings(settings)
