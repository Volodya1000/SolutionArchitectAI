"""Explicit live acceptance check; never invoked by ordinary CI."""

import argparse
import asyncio
import json
from collections.abc import AsyncIterator
from time import monotonic
from typing import ClassVar
from uuid import uuid4

import httpx
from dishka import AsyncContainer, make_async_container
from pydantic import BaseModel, ConfigDict

from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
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
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.documents import DocumentProvider
from solution_architect_ai.di.extraction import ExtractionProvider
from solution_architect_ai.di.llm_transport import LLMHttpClients
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.di.providers import AppProvider
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.llm.response_decoder import decode_response


class Answer(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(extra="forbid")
    count: int


def report(check: str, started: float, **values: object) -> None:
    print(
        json.dumps({"check": check, "seconds": round(monotonic() - started, 3), **values}),
        flush=True,
    )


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
            "max_tokens": 128,
        },
        timeout=settings.llm.retry.request_timeout_seconds,
    )
    report(
        "minimal_httpx",
        started,
        status=response.status_code,
        request_id=response.headers.get("x-request-id"),
    )
    response.raise_for_status()
    content: object = response.json()["choices"][0]["message"]["content"]
    if content != "OK":
        raise RuntimeError("Minimal response did not match the acceptance prompt")


async def streaming(chat: LLM) -> None:
    started: float = monotonic()
    parts: list[str] = []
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
            parts.append(chunk.text)
    if "".join(parts).strip() != "OK":
        raise RuntimeError("Streaming response did not match the acceptance prompt")
    report("langchain_streaming", started, content="OK", chunks=len(parts))


async def structured(generator: StructuredOutputGenerator, settings: Settings) -> None:
    mode: StructuredMode
    for mode in StructuredMode:
        started: float = monotonic()
        request: StructuredRequest = StructuredRequest(
            messages=(StructuredMessage(MessageRole.USER, 'Return JSON: {"count": 7}'),),
            profile=ModelProfile(settings.llm.model, mode, settings.llm.context_window, 1024),
        )
        response: StructuredResponse[Answer] = await generator.structured_model.invoke(
            request, Answer
        )
        value: Answer = decode_response(response, Answer)
        if value.count != 7:
            raise RuntimeError("Structured response did not match the acceptance prompt")
        report(mode.value, started, result=value.model_dump(), finish_reason=response.finish_reason)


async def run() -> None:
    settings: Settings = bootstrap()
    container: AsyncContainer = make_async_container(
        AppProvider(), DocumentProvider(), ExtractionProvider(), context={Settings: settings}
    )
    async with container:
        clients: LLMHttpClients = await container.get(LLMHttpClients)
        await minimal(clients, settings)
        chat: LLM = await container.get(LLM)
        started: float = monotonic()
        status: ModelStatus = await chat.status()
        report("model_status", started, **status.model_dump())
        if not status.available:
            raise RuntimeError("Configured model is not available")
        await streaming(chat)
        await structured(await container.get(StructuredOutputGenerator), settings)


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
