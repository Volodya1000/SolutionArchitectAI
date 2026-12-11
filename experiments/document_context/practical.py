"""Two project documents through production extraction; at most four real LLM requests."""

import argparse
import asyncio
import json
import os
import subprocess  # nosec B404
from contextlib import AsyncExitStack
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Final
from uuid import UUID, uuid5

import httpx
from pydantic import BaseModel, SecretStr, TypeAdapter

from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.agents.extraction_result_mapper import verify_result
from solution_architect_ai.application.internal.agents.requirements_extraction_agent import (
    RequirementsExtractionAgent,
)
from solution_architect_ai.application.internal.context.context_models import ContextPack
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.models.extraction_agent_models import (
    AgentRequest,
    AgentResult,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    StructuredModel,
)
from solution_architect_ai.config.models import LLMSettings, RetryConfig
from solution_architect_ai.config.settings import Settings
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.llm.http_clients import LLMHttpClients
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.parsers.document_parser import DocumentParser
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

ROOT: Final[Path] = Path(__file__).resolve().parents[2]
SOURCES: Final[tuple[tuple[str, str], ...]] = (
    ("docs/examples/reporting-system.md", "text/markdown"),
    ("docs/technical/evidence/example-live-audit/parts-i-ii.pdf", "application/pdf"),
)
SCOPE: Final[str] = (
    "Извлечь требования из частей I и II. Часть III и ожидаемая архитектура не добавляют требований."
)
IDENTITY: Final[UUID] = UUID("10000000-0000-4000-8000-000000000073")


@dataclass(frozen=True)
class RecordedAttempt:
    profile: ModelProfile
    messages: tuple[StructuredMessage, ...]
    text: str | None
    finish_reason: str | None
    input_tokens: int
    output_tokens: int
    seconds: float
    error: str | None = None


class RecordingModel:
    def __init__(self, delegate: StructuredModel) -> None:
        self.delegate: StructuredModel = delegate
        self.attempts: list[RecordedAttempt] = []

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        started: float = monotonic()
        try:
            response: StructuredResponse[T] = await self.delegate.invoke(request, schema)
        except StructuredGenerationFailure as error:
            self.attempts.append(
                RecordedAttempt(
                    request.profile,
                    request.messages,
                    None,
                    None,
                    0,
                    0,
                    monotonic() - started,
                    error.reason.value,
                )
            )
            raise
        self.attempts.append(
            RecordedAttempt(
                request.profile,
                request.messages,
                response.text,
                response.finish_reason,
                response.input_tokens,
                response.output_tokens,
                monotonic() - started,
            )
        )
        return response


def settings() -> Settings:
    profile: LLMSettings = LLMSettings(
        base_url=os.environ["SAA_LLM__BASE_URL"],
        model=os.environ["SAA_LLM__MODEL"],
        api_key=SecretStr(os.environ["SAA_LLM__API_KEY"]),
        trust_env=True,
        context_window=1048576,
        input_limit=131072,
        shared_context=False,
        output_limit=65536,
        service_tokens=512,
        structured_mode="json_text",
        approximate_chars_per_token=2,
        response_expansion=2,
        temperature=0.2,
        retry=RetryConfig(
            network_retries=1,
            validation_retries=1,
            max_total_requests=4,
            deadline_seconds=1800,
            request_timeout_seconds=600,
        ),
    )
    return Settings(config_root=ROOT, mode="test", llm=profile)


async def extract_document(
    source: tuple[str, str],
    configuration: Settings,
    clients: LLMHttpClients,
    budget: ExecutionBudget,
) -> dict[str, object]:
    filename, mime = source
    path: Path = ROOT / filename
    content: bytes = await asyncio.to_thread(path.read_bytes)
    version_id: UUID = uuid5(IDENTITY, filename + sha256(content).hexdigest())
    document: ParsedDocument = DocumentParser().parse(
        uuid5(IDENTITY, filename), version_id, content, path.name, mime
    )
    provider: ExtractionProvider = ExtractionProvider()
    pack: ContextPack = provider.extraction_context_builder(configuration).build((document,), SCOPE)
    if len(pack.parts) != 1:
        raise ValueError("Practical document unexpectedly split; do not launch extra requests")
    recorder: RecordingModel = RecordingModel(provider.structured_model(configuration, clients))
    agent: RequirementsExtractionAgent = RequirementsExtractionAgent(
        provider.structured_output_generator(
            configuration,
            TenacityRetryExecutor(),
            AsyncioTechnicalExecution(),
            PydanticResponseDecoder(),
            recorder,
        )
    )
    record: dict[str, object] = {
        "source": filename,
        "sha256": document.sha256,
        "parsed": asdict(document),
        "context": TypeAdapter(ContextPack).dump_python(pack, mode="json"),
        "status": "failed",
    }
    try:
        result: AgentResult = await agent.extract(
            AgentRequest(
                IDENTITY,
                version_id,
                IDENTITY,
                version_id,
                pack.parts[0],
                provider.extraction_policy(configuration).profile,
            ),
            budget,
        )
        mapped: PartResult = verify_result(result.payload, pack.parts[0])
        record.update(
            {
                "status": "validated_candidate",
                "extraction": result.payload.model_dump(mode="json"),
                "mapped": mapped.model_dump(mode="json"),
            }
        )
    except StructuredGenerationFailure as error:
        record["error"] = error.reason.value
    finally:
        record["attempts"] = [asdict(attempt) for attempt in recorder.attempts]
        current: bytes = await asyncio.to_thread(path.read_bytes)
        if sha256(current).hexdigest() != document.sha256:
            raise ValueError("Source changed during extraction")
    return record


async def execute() -> dict[str, object]:
    configuration: Settings = settings()
    budget: ExecutionBudget = ExecutionBudget(
        4, monotonic() + 1800, 600, network_retries=1, correction_retries=1
    )
    records: list[dict[str, object]] = []
    async with AsyncExitStack() as stack:
        sync_client: httpx.Client = stack.enter_context(httpx.Client(trust_env=True))
        async_client: httpx.AsyncClient = await stack.enter_async_context(
            httpx.AsyncClient(trust_env=True)
        )
        clients: LLMHttpClients = LLMHttpClients(sync_client, async_client)
        for source in SOURCES:
            records.append(await extract_document(source, configuration, clients, budget))
    return {
        "model_configuration": configuration.llm.model_dump(mode="json", exclude={"api_key"}),
        "pipeline_versions": current_extraction_pipeline_versions().model_dump(mode="json"),
        "budget": {
            "requests": budget.requests,
            "corrections": budget.corrections,
            "network_failures": budget.network_failures,
        },
        "documents": records,
    }


def main() -> None:
    cli: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path, required=True)
    args: argparse.Namespace = cli.parse_args()
    output: Path = args.output
    if output.exists():
        raise ValueError("Do not overwrite recorded evidence")
    implementation: str = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()  # nosec B603 B607
    record: dict[str, object] = {"implementation_sha": implementation, **asyncio.run(execute())}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as destination:
        destination.write(json.dumps(record, default=str, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
