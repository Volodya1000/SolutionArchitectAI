"""Explicit live acceptance check; never invoked by ordinary CI."""

import argparse
import asyncio
import json
from collections.abc import AsyncIterator
from time import monotonic
from typing import ClassVar, Literal, TypedDict
from uuid import uuid4

import httpx
from dishka import AsyncContainer, make_async_container
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from solution_architect_ai.application.models.inbound.chat_dto import MessageView, ModelStatus
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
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
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.di.providers.app import AppProvider
from solution_architect_ai.di.providers.documents import DocumentProvider
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients


class Answer(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    count: int


class DiagnosticResult(TypedDict, total=False):
    status: int
    request_id: str | None
    model: str
    available: bool
    content: str
    chunks: int
    count: int
    finish_reason: str | None


def report(check: str, started: float, result: DiagnosticResult) -> None:
    # A single typed payload for this small diagnostic script.
    print(
        json.dumps({"check": check, "seconds": round(monotonic() - started, 3), **result}),
        flush=True,
    )


class CompletionMessage(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(strict=True, hide_input_in_errors=True)
    content: str
    refusal: str | None = None


class CompletionChoice(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(strict=True, hide_input_in_errors=True)
    message: CompletionMessage
    finish_reason: Literal["stop"]


class Completion(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(strict=True, hide_input_in_errors=True)
    choices: list[CompletionChoice] = Field(min_length=1, max_length=1)


async def minimal(clients: LLMHttpClients, settings: Settings) -> None:
    started: float = monotonic()
    key: str = settings.llm.api_key.get_secret_value() if settings.llm.api_key else "local-test"
    response: httpx.Response = await clients.asynchronous.post(
        settings.llm.base_url.rstrip("/") + "/chat/completions",
        headers={"Authorization": "Bearer " + key},
        json={
            "model": settings.llm.model,
            "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
            "temperature": 0,
            "max_tokens": min(128, settings.llm.output_limit),
        },
        timeout=settings.llm.retry.request_timeout_seconds,
    )
    response.raise_for_status()
    try:
        completion: Completion = Completion.model_validate_json(response.content)
    except ValidationError:
        raise RuntimeError("Minimal response has an invalid completion envelope") from None
    message: CompletionMessage = completion.choices[0].message
    if message.content != "OK" or message.refusal:
        raise RuntimeError("Minimal response did not match the acceptance prompt")
    report(
        "minimal_httpx",
        started,
        {"status": response.status_code, "request_id": response.headers.get("x-request-id")},
    )


def stream_finish(chunk: Chunk, previous: str | None) -> str | None:
    if previous is not None and chunk.text:
        raise RuntimeError("Streaming response contains text after completion")
    if chunk.finish is not None and chunk.finish != "stop":
        raise RuntimeError("Streaming response did not finish successfully")
    return chunk.finish or previous


async def streaming(chat: LLM) -> None:
    started: float = monotonic()
    parts: list[str] = []
    finish: str | None = None
    chunks: AsyncIterator[Chunk]
    chunk: Chunk
    async with chat.stream(
        [
            MessageView(
                id=uuid4(),
                role=MessageRole.USER,
                content="Reply with exactly: OK",
                position=0,
                incomplete=False,
            )
        ]
    ) as chunks:
        async for chunk in chunks:
            finish = stream_finish(chunk, finish)
            parts.append(chunk.text)
    if finish != "stop" or "".join(parts).strip() != "OK":
        raise RuntimeError("Streaming response did not match the acceptance prompt")
    report(
        "langchain_streaming",
        started,
        {"content": "OK", "chunks": len(parts), "finish_reason": finish},
    )


async def structured(model: StructuredModel, decoder: ResponseDecoder, settings: Settings) -> None:
    mode: StructuredMode
    for mode in StructuredMode:
        started: float = monotonic()
        request: StructuredRequest = StructuredRequest(
            messages=(StructuredMessage(MessageRole.USER, 'Return JSON: {"count": 7}'),),
            profile=ModelProfile(
                settings.llm.model,
                mode,
                settings.llm.context_window,
                settings.llm.output_limit,
                settings.llm.service_tokens,
            ),
        )
        response: StructuredResponse[Answer] = await model.invoke(request, Answer)
        value: Answer = decoder.decode(response, Answer)
        if value.count != 7:
            raise RuntimeError("Structured response did not match the acceptance prompt")
        report(mode.value, started, {"count": value.count, "finish_reason": response.finish_reason})


def diagnostic_settings(settings: Settings) -> Settings:
    # Reserve at most 128 answer tokens in addition to the configured service budget.
    if settings.llm.output_limit <= settings.llm.service_tokens:
        raise ValueError("Configured LLM profile leaves no diagnostic output budget")
    if settings.llm.output_limit + settings.llm.service_tokens >= settings.llm.context_window:
        raise ValueError("Configured LLM profile leaves no diagnostic input budget")
    return settings.model_copy(
        update={
            "llm": settings.llm.model_copy(
                update={
                    "output_limit": min(
                        settings.llm.output_limit, settings.llm.service_tokens + 128
                    )
                }
            )
        }
    )


async def run() -> None:
    settings: Settings = diagnostic_settings(bootstrap())
    container: AsyncContainer = make_async_container(
        AppProvider(), DocumentProvider(), ExtractionProvider(), context={Settings: settings}
    )
    async with container:
        clients: LLMHttpClients = await container.get(LLMHttpClients)
        await minimal(clients, settings)
        chat: LLM = await container.get(LLM)
        started: float = monotonic()
        status: ModelStatus = await chat.status()
        report("model_status", started, {"model": status.model, "available": status.available})
        if not status.available:
            raise RuntimeError("Configured model is not available")
        await streaming(chat)
        await structured(
            await container.get(StructuredModel), await container.get(ResponseDecoder), settings
        )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--live",
        action="store_true",
        required=True,
        help="Authorize requests to the configured real model",
    )
    parser.parse_args()
    asyncio.run(run())


if __name__ == "__main__":
    main()
