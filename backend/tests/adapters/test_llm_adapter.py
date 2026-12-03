import json
from collections.abc import AsyncIterator
from typing import Final, override

import httpx
import pytest
from langchain_openai import ChatOpenAI

from backend.test_helpers.model_http_clients import model_http_clients
from solution_architect_ai.application.errors.chat_errors import GenerationFailure
from solution_architect_ai.application.models.inbound.chat_dto import ModelStatus
from solution_architect_ai.application.models.outbound.chat_models import Chunk
from solution_architect_ai.infrastructure.llm.chat import LangChainLLM

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


@pytest.mark.parametrize(
    ("configured", "listed", "available"),
    [
        ("gemini-test", ["models/gemini-test"], True),
        ("models/gemini-test", ["gemini-test"], True),
        ("gemini-test", ["gemini-test"], True),
        ("models/gemini-test", ["models/gemini-test"], True),
        ("gemini-test", ["models/other-gemini-test"], False),
        ("gemini-test", [], False),
    ],
)
async def test_status_normalizes_only_model_comparison(
    configured: str, listed: list[str], available: bool
) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.path == "/v1/models":
            return httpx.Response(
                200,
                json={
                    "object": "list",
                    "data": [
                        {"id": name, "object": "model", "created": 1, "owned_by": "test"}
                        for name in listed
                    ],
                },
            )
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream"},
            content='data: {"id":"test","object":"chat.completion.chunk","created":1,"model":"test","choices":[{"index":0,"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n',
        )

    async with model_http_clients(respond) as clients:
        model: ChatOpenAI = ChatOpenAI(
            model=configured,
            api_key="local-test",
            base_url="http://local.test/v1",
            http_async_client=clients.asynchronous,
            http_client=clients.synchronous,
            http_socket_options=(),
            max_retries=0,
            stream_usage=False,
        )
        adapter: LangChainLLM = LangChainLLM(model)
        assert await adapter.status() == ModelStatus(model=configured, available=available)
        received: list[str] = []
        await collect(adapter, received)
        assert "".join(received) == "OK"
        assert json.loads(requests[-1].content)["model"] == configured


class BrokenStream(httpx.AsyncByteStream):
    def __init__(self) -> None:
        self.closed: bool = False

    @override
    async def __aiter__(self) -> AsyncIterator[bytes]:
        yield b'data: {"id":"test","object":"chat.completion.chunk","created":1,"model":"test","choices":[{"index":0,"delta":{"content":"partial"},"finish_reason":null}]}\n\n'
        raise httpx.RemoteProtocolError("Synthetic interrupted stream")

    @override
    async def aclose(self) -> None:
        self.closed = True


async def collect(adapter: LangChainLLM, received: list[str]) -> None:
    chunks: AsyncIterator[Chunk]
    chunk: Chunk
    async with adapter.stream([]) as chunks:
        async for chunk in chunks:
            received.append(chunk.text)


async def test_interrupted_transport_is_typed_and_closed() -> None:
    stream: BrokenStream = BrokenStream()

    def respond(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=stream)

    async with model_http_clients(respond) as clients:
        model: ChatOpenAI = ChatOpenAI(
            model="test",
            api_key="local-test",
            base_url="http://local.test/v1",
            http_async_client=clients.asynchronous,
            http_client=clients.synchronous,
            max_retries=0,
            stream_usage=False,
        )
        adapter: LangChainLLM = LangChainLLM(model)
        received: list[str] = []
        error: pytest.ExceptionInfo[GenerationFailure]
        with pytest.raises(GenerationFailure) as error:
            await collect(adapter, received)
        assert received == ["partial"]
        assert error.value.retryable is True
        assert stream.closed


async def test_sdk_does_not_add_hidden_network_retries() -> None:
    requests: list[httpx.Request] = []

    def unavailable(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            503, headers={"Retry-After": "3"}, json={"error": {"message": "synthetic unavailable"}}
        )

    async with model_http_clients(unavailable) as clients:
        model: ChatOpenAI = ChatOpenAI(
            model="test",
            api_key="local-test",
            base_url="http://local.test/v1",
            http_async_client=clients.asynchronous,
            http_client=clients.synchronous,
            max_retries=0,
            stream_usage=False,
        )
        error: pytest.ExceptionInfo[GenerationFailure]
        with pytest.raises(GenerationFailure) as error:
            await collect(LangChainLLM(model), [])
        assert error.value.retryable is True
        assert error.value.retry_after == 3
        assert len(requests) == 1
