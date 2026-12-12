"""Isolated measurement stand; never use this adapter wrapper in production."""

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Protocol, TypedDict
from unittest.mock import patch

import psycopg
import uvicorn
from dotenv import load_dotenv
from psycopg import sql
from pydantic import BaseModel

from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationPayload,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.main import bootstrap, create_app
from solution_architect_ai.di.migrate import migrate
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel


class TraceRecord(TypedDict, total=False):
    at: str
    schema: str
    transport: str
    seconds: float
    input_tokens: int
    output_tokens: int
    error_type: str
    reason: str
    finish_reason: str | None


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("real", "controlled", "baseline"))
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--password-file", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--database", required=True)
    parser.add_argument("--database-port", type=int, required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--fake-url", default="http://127.0.0.1:8001/v1")
    parser.add_argument("--plantuml-url", default="http://127.0.0.1:8080")
    arguments: argparse.Namespace = parser.parse_args()
    mode: str = arguments.mode
    state: Path = arguments.state.resolve()
    state.mkdir(parents=True, exist_ok=True)
    (state / "files").mkdir(exist_ok=True)
    key: str
    for key in list(os.environ):
        if key.startswith(("SAA_", "COMPOSE_")):
            del os.environ[key]
    load_dotenv(arguments.profile, override=True)
    password: str = arguments.password_file.read_text(encoding="utf-8").strip()
    database: str = arguments.database
    with psycopg.connect(
        host="127.0.0.1",
        port=arguments.database_port,
        user="solution_architect",
        password=password,
        dbname="postgres",
        autocommit=True,
    ) as connection:
        if (
            connection.execute(
                "SELECT 1 FROM pg_database WHERE datname = %s", (database,)
            ).fetchone()
            is None
        ):
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
    os.environ.update(
        {
            "SAA_MODE": "production",
            "SAA_CONFIG_ROOT": str(Path.cwd()),
            "SAA_DATABASE__HOST": "127.0.0.1",
            "SAA_DATABASE__PORT": str(arguments.database_port),
            "SAA_DATABASE__USER": "solution_architect",
            "SAA_DATABASE__DATABASE": database,
            "SAA_DATABASE__CREDENTIALS__PASSWORD": password,
            "SAA_GIT__ROOT": str(state / "git"),
            "SAA_STORAGE__ROOT": str(state / "files"),
            "SAA_PLANTUML__BASE_URL": arguments.plantuml_url,
        }
    )
    if mode != "real":
        os.environ.update(
            {
                "SAA_LLM__BASE_URL": arguments.fake_url,
                "SAA_LLM__MODEL": "fake-chat",
                "SAA_LLM__CONNECTION_MODE": "fake",
                "SAA_LLM__API_KEY": "local-no-external-key",
            }
        )
    serve(mode, state, arguments.port)


def serve(mode: str, state: Path, port: int) -> None:
    class ModelInvocation(Protocol):
        async def __call__[T: BaseModel](
            self, model: LangChainStructuredModel, request: StructuredRequest, schema: type[T], /
        ) -> StructuredResponse[T]: ...

    settings: Settings = bootstrap()
    assert settings.llm.context_window == 12288
    assert settings.llm.output_limit == 6912
    assert settings.llm.structured_mode == "json_text"
    if mode == "real":
        assert settings.llm.model == "gemini-3.1-flash-lite"
    original: ModelInvocation = LangChainStructuredModel.invoke
    window_file: Path = state / "failure-window.json"
    failed_window: tuple[str, ...] | None = (
        tuple(json.loads(window_file.read_text(encoding="utf-8"))) if window_file.exists() else None
    )

    def record(value: TraceRecord) -> None:
        with (state / "trace.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(value, ensure_ascii=False) + "\n")

    async def traced[T: BaseModel](
        model: LangChainStructuredModel, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        nonlocal failed_window
        started: float = perf_counter()
        event: TraceRecord = {
            "at": datetime.now(UTC).isoformat(),
            "schema": schema.__name__,
            "transport": "gemini" if mode == "real" else "fake_http",
        }
        if mode != "real" and schema.__name__ == "ClarificationSet":
            payload: ClarificationPayload = ClarificationPayload.model_validate_json(
                request.messages[1].content
            )
            signature: tuple[str, ...] = tuple(
                fragment.fragment_id for fragment in payload.fragments
            )
            if failed_window is None:
                failed_window = signature
                await asyncio.to_thread(
                    window_file.write_text, json.dumps(signature), encoding="utf-8"
                )
            if signature == failed_window and not (state / "allow-retry").exists():
                result: T = schema.model_validate(
                    {
                        "questions": [
                            {
                                "gap_key": "controlled-resume-policy",
                                "text": "Как продолжить после отказа?",
                                "basis": "Уточнить обработку отказа",
                                "dependent_decision": "Восстановление",
                                "blocking": True,
                                "requirement_ids": [payload.requirements[0].id],
                                "evidence": [
                                    {
                                        "fragment_id": payload.fragments[-2].fragment_id,
                                        "quote": payload.fragments[-1].text,
                                    }
                                ],
                            }
                        ]
                    }
                )
                record({**event, "transport": "controlled", "seconds": perf_counter() - started})
                return StructuredResponse(result.model_dump_json(), "stop", parsed=result)
        try:
            response: StructuredResponse[T] = await original(model, request, schema)
        except Exception as error:
            record(
                {
                    **event,
                    "seconds": perf_counter() - started,
                    "error_type": type(error).__name__,
                    "reason": str(getattr(error, "reason", "adapter_error")),
                }
            )
            raise
        record(
            {
                **event,
                "seconds": perf_counter() - started,
                "input_tokens": response.input_tokens,
                "output_tokens": response.output_tokens,
                "finish_reason": response.finish_reason,
            }
        )
        return response

    with patch.object(LangChainStructuredModel, "invoke", traced):
        asyncio.run(migrate(), loop_factory=asyncio.SelectorEventLoop)
        server: uvicorn.Server = uvicorn.Server(
            uvicorn.Config(create_app(), host="127.0.0.1", port=port)
        )
        asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    main()
