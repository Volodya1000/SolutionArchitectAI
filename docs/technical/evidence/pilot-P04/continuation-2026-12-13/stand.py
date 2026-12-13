"""Isolated live P04 stand. Inherit credentials; never print or persist them."""

import argparse
import asyncio
import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Protocol
from unittest.mock import patch

import psycopg
import uvicorn
from psycopg import sql
from openai import APIStatusError
from pydantic import BaseModel

from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import render_messages, token_messages
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.di.migrate import migrate
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel


class Invocation(Protocol):
    async def __call__[T: BaseModel](
        self, model: LangChainStructuredModel, request: StructuredRequest, schema: type[T], /
    ) -> StructuredResponse[T]: ...


def quota_metadata(error: Exception) -> dict[str, object]:
    result: dict[str, object] = {"retry_after": getattr(error, "retry_after", None)}
    cause: BaseException | None = error.__context__
    if not isinstance(cause, APIStatusError):
        return result
    result["http_status"] = cause.status_code
    result["retry_after_header"] = cause.response.headers.get("retry-after")
    body: object = cause.body
    if not isinstance(body, dict):
        return result
    payload: object = body.get("error", body)
    if not isinstance(payload, dict):
        return result
    result["provider_status"] = payload.get("status")
    details: object = payload.get("details", [])
    if not isinstance(details, list):
        return result
    quotas: list[dict[str, object]] = []
    for detail in details:
        if not isinstance(detail, dict):
            continue
        if "retryDelay" in detail:
            result["provider_retry_delay"] = detail["retryDelay"]
        violations: object = detail.get("violations", [])
        if isinstance(violations, list):
            quotas.extend({key: item[key] for key in ("quotaMetric", "quotaId", "quotaValue") if key in item} for item in violations if isinstance(item, dict))
    if quotas:
        result["quotas"] = quotas
    return result


def configure_gemini() -> None:
    os.environ.update({
        "SAA_LLM__CONTEXT_WINDOW": "1048576",
        "SAA_LLM__INPUT_LIMIT": "32768",
        "SAA_LLM__SHARED_CONTEXT": "false",
        "SAA_LLM__SERVICE_TOKENS": "512",
        "SAA_LLM__OUTPUT_LIMIT": "16384",
        "SAA_LLM__STRUCTURED_MODE": "json_text",
        "SAA_LLM__CONNECTION_MODE": "external",
        "SAA_LLM__TRUST_ENV": "true",
    })


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--database-port", type=int, default=55404)
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--minimum-start-interval", type=float, default=6)
    arguments: argparse.Namespace = parser.parse_args()
    state: Path = arguments.state.resolve()
    state.mkdir(parents=True, exist_ok=True)
    (state / "files").mkdir(exist_ok=True)
    password: str = os.environ.get("P04_DATABASE_PASSWORD", "p04-isolated-only")
    with psycopg.connect(
        host="127.0.0.1", port=arguments.database_port,
        user="solution_architect", password=password, dbname="postgres", autocommit=True,
    ) as connection:
        if connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (arguments.database,)
        ).fetchone() is None:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(arguments.database)))
    os.environ.update({
        "SAA_MODE": "production",
        "SAA_CONFIG_ROOT": str(Path.cwd()),
        "SAA_DATABASE__HOST": "127.0.0.1",
        "SAA_DATABASE__PORT": str(arguments.database_port),
        "SAA_DATABASE__DATABASE": arguments.database,
        "SAA_DATABASE__CREDENTIALS__PASSWORD": password,
        "SAA_GIT__ROOT": str(state / "git"),
        "SAA_STORAGE__ROOT": str(state / "files"),
        "SAA_LLM__RETRY__BACKOFF_INITIAL": "60",
        "SAA_LLM__RETRY__BACKOFF_MAX": "60",
    })
    configure_gemini()
    settings = bootstrap()
    assert settings.llm.model == "gemini-3.1-flash-lite"
    assert settings.llm.base_url == "https://generativelanguage.googleapis.com/v1beta/openai/"
    version: dict[str, object] = {
        "sha": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        "minimum_start_interval_seconds": arguments.minimum_start_interval,
        "dirty_tracked": bool(subprocess.check_output(["git", "diff", "HEAD", "--name-only"], text=True).strip()),
        "model": settings.llm.model,
        "context_window": settings.llm.context_window,
        "output_limit": settings.llm.output_limit,
        "input_limit": settings.llm.input_limit,
        "shared_context": settings.llm.shared_context,
        "service_tokens": settings.llm.service_tokens,
        "approximate_chars_per_token": settings.llm.approximate_chars_per_token,
        "response_expansion": settings.llm.response_expansion,
        "structured_mode": settings.llm.structured_mode,
        "retry": settings.llm.retry.model_dump(),
    }
    version_path: Path = state / "version.json"
    if not version_path.exists():
        version_path.write_text(json.dumps(version, indent=2), encoding="utf-8")
    boot_name: str = "boot-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ") + ".json"
    (state / boot_name).write_text(json.dumps(version, indent=2), encoding="utf-8")
    original: Invocation = LangChainStructuredModel.invoke

    next_start: float = 0

    async def traced[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T],
    ) -> StructuredResponse[T]:
        nonlocal next_start
        waiting: float = max(0, next_start - perf_counter())
        if waiting:
            await asyncio.sleep(waiting)
        started: float = perf_counter()
        next_start = started + arguments.minimum_start_interval
        counter = LangChainTokenCounter(settings.llm.approximate_chars_per_token, chat_prompt=False)
        event: dict[str, object] = {
            "rendered_tokens": counter.count(token_messages(render_messages(request, schema))),
            "input_budget": request.profile.input_budget,
            "at": datetime.now(UTC).isoformat(), "schema": schema.__name__,
            "pacing_seconds": waiting,
            "transport": "gemini", "messages": [message.content for message in request.messages],
        }
        try:
            response: StructuredResponse[T] = await original(model, request, schema)
            event.update({
                "input_tokens": response.input_tokens, "output_tokens": response.output_tokens,
                "finish_reason": response.finish_reason, "response": response.text,
            })
            return response
        except Exception as error:
            event.update({"error_type": type(error).__name__, "reason": str(getattr(error, "reason", "adapter_error"))})
            event["quota"] = quota_metadata(error)
            raise
        finally:
            event["seconds"] = perf_counter() - started
            with (state / "trace.jsonl").open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")

    with patch.object(LangChainStructuredModel, "invoke", traced):
        asyncio.run(migrate())
        uvicorn.run(create_app(), host="127.0.0.1", port=arguments.port)


if __name__ == "__main__":
    main()
