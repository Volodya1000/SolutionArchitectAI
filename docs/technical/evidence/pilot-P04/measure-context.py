"""Compare full/compact request packing for identical saved data, without LLM calls."""

import argparse
import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from pydantic import BaseModel, TypeAdapter

from solution_architect_ai.application.internal.context.clarifications import clarification_context_builder as builder_module
from solution_architect_ai.application.internal.context.clarifications import clarification_context_planner as planner_module
from solution_architect_ai.application.internal.models.clarification_context_models import ClarificationPayload
from solution_architect_ai.application.internal.models.clarification_context_models import ClarificationContext
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.extraction_pipeline import current_extraction_pipeline_versions
from solution_architect_ai.application.internal.workflows.structured_output_generator import StructuredOutputGenerator
from solution_architect_ai.application.models.inbound.extraction_models import RequirementView
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import ExtractionPipelineVersions
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile, StructuredMode
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest, StructuredResponse
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor


class NoModel:
    async def invoke[T: BaseModel](self, request: StructuredRequest, schema: type[T]) -> StructuredResponse[T]:
        raise AssertionError("This measurement must not invoke a model")


def full_payload(payload: ClarificationPayload, versions: ExtractionPipelineVersions | None) -> str:
    return payload.model_dump_json()


async def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("record", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    arguments: argparse.Namespace = parser.parse_args()
    data: dict[str, object] = json.loads(arguments.record.read_text(encoding="utf-8"))
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(data["parsed"])
    requirements: list[RequirementView] = TypeAdapter(list[RequirementView]).validate_python(data["run"]["requirements"])
    stored: dict[str, object] = data["run"]["model_profile"]
    profile: ModelProfile = ModelProfile(
        stored["model"], StructuredMode(stored["structured_mode"]), stored["context_window"],
        stored["output_limit"], stored["service_tokens"], stored["input_limit"], stored["shared_context"],
    )
    original: ClarificationContext = builder_module.ClarificationContextBuilder().build_fragments(
        builder_module.ClarificationContextBuilder().build((document,), [], [], [], profile).part.fragments,
        requirements, [], [], profile, pipeline_versions=current_extraction_pipeline_versions(),
    )
    generator: StructuredOutputGenerator = StructuredOutputGenerator(
        NoModel(), GenerationPolicy(1, 1800, 2, 128, 60, profile.input_budget),
        LangChainTokenCounter(stored["approximate_chars_per_token"], chat_prompt=False), retry_executor=TenacityRetryExecutor(),
        technical_execution=AsyncioTechnicalExecution(), response_decoder=PydanticResponseDecoder(),
    )
    planner: planner_module.ClarificationContextPlanner = planner_module.ClarificationContextPlanner(generator, 2)
    with patch.object(builder_module, "clarification_payload_json", full_payload), patch.object(planner_module, "clarification_payload_json", full_payload):
        before: list[ClarificationContext] = await planner.plan(original)
    after: list[ClarificationContext] = await planner.plan(original)
    metrics: dict[str, object] = {"input_record": str(arguments.record), "model_calls": 0, "profile": {
        "context": profile.context_window, "output": profile.output_limit, "service_tokens": profile.service_tokens,
        "input_limit": profile.input_limit, "shared_context": profile.shared_context,
        "approximate_chars_per_token": stored["approximate_chars_per_token"],
    }}
    for label, windows in (("before", before), ("after", after)):
        sources: set[tuple[str, int, str]] = {(str(fragment.fragment_id), fragment.offset, fragment.text) for window in windows for fragment in window.part.fragments}
        assert sources == {(str(fragment.fragment_id), fragment.offset, fragment.text) for fragment in original.part.fragments}
        assert set().union(*(window.requirement_ids for window in windows)) == original.requirement_ids
        metrics[label] = {"windows": len(windows), "request_characters": sum(len(window.part.messages[-1].content) for window in windows), "complete_sources": True, "complete_requirement_ids": True}
    arguments.output.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
