"""Sequential, resumable opt-in Gemini probes of predeclared isolated variants."""

import argparse
import asyncio
import json
import os
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic
from typing import Final
from uuid import uuid5
from zipfile import ZipFile

import httpx
from langchain_openai import ChatOpenAI
from pydantic import JsonValue, SecretStr, TypeAdapter

from solution_architect_ai.application.errors.structured_errors import (
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.architecture.evidence.references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.architecture.review.preview import (
    preview,
)
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CreateInternalComponent,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
)
from solution_architect_ai.application.internal.models.execution_budget import (
    ExecutionBudget,
)
from solution_architect_ai.application.internal.prompts.correction import (
    LEGACY_CORRECTION as CORRECTION_PROMPT,
)
from solution_architect_ai.application.internal.prompts.design_prompt import (
    design_messages,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.domain.architecture.model import ObjectKind
from solution_architect_ai.domain.messages import MessageRole
from solution_architect_ai.infrastructure.llm.structured_model import (
    LangChainStructuredModel,
)
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import load_dataset
from tools.design_evaluation.reliability_transport import (
    CorrectionProbe,
    GoogleServingResponse,
    NativeServingResponse,
    PacedModel,
    ServingResponse,
)
from tools.design_evaluation.reliability_variants import (
    DEVIATION_GUIDANCE,
    REUSE_PROMPT,
    compact_pins,
    expand_pins,
)
from tools.design_evaluation.run_models import EvaluationProfile, RunResult
from tools.design_evaluation.runner import (
    MESSAGES,
    PROPOSAL_NAMESPACE,
    ObservedModel,
    case_context,
    digest,
    generator_for,
    model_profile,
)

JSON: Final[TypeAdapter[JsonValue]] = TypeAdapter(JsonValue)


def projected_context(context: DesignContext) -> DesignContext:
    original: JsonValue = JSON.validate_json(context.manifest_json)
    pins: dict[str, JsonValue] = {}
    value: JsonValue = compact_pins(original, pins)
    if expand_pins(value, pins) != original:
        raise ValueError("Projection lost information")
    payload: str = json.dumps(
        {"context": value, "source_pins": pins},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return replace(context, manifest_json=payload, input_digest=digest(payload))


def seed_correction(
    context: DesignContext,
    messages: tuple[StructuredMessage, ...],
    variant: str,
    case_id: str,
) -> tuple[StructuredMessage, ...]:
    with ZipFile("docs/technical/evidence/stage6-json-fix-2026-12-02/series-full.zip") as archive:
        seed: RunResult = RunResult.model_validate_json(archive.read(f"{case_id}-1.json"))
    previous: str = seed.attempts[0].content or ""
    initial: DesignResponse = DesignResponse.model_validate_json(previous)
    assert isinstance(initial.result, DesignProposal)
    assert isinstance(initial.result.choice, CreateInternalComponent)
    feedback: str = ""
    try:
        DesignReferenceResolver(context).resolve_object(
            initial.result.choice.owner_ref,
            field="result.choice.owner_ref",
            object_kind=ObjectKind.SYSTEM,
        )
    except EvidenceValidationFailure as error:
        feedback = (
            CORRECTION_PROMPT
            + f" Validation diagnostic: {error.field_path}: {error.reason}. Preserve all other correct fields and their types. Return the corrected full object."
        )
    if not feedback:
        raise ValueError("Archived seed no longer reproduces the diagnostic")
    if variant == "B1":
        messages += (
            StructuredMessage(
                MessageRole.USER,
                json.dumps(
                    {
                        "untrusted_previous_response": previous[:12000],
                        "truncated": len(previous) > 12000,
                    },
                    ensure_ascii=False,
                ),
            ),
        )
    return (*messages, StructuredMessage(MessageRole.USER, feedback))


@dataclass(frozen=True)
class ProbeInputs:
    context: DesignContext
    messages: tuple[StructuredMessage, ...]
    profile: EvaluationProfile
    schema: type[DesignResponse]
    variant: str
    case_id: str


def prepare_inputs(
    arguments: argparse.Namespace,
) -> ProbeInputs:
    if os.environ.get("SAA_LLM__MODEL") != "gemini-3.1-flash-lite":
        raise ValueError("The configured model must be gemini-3.1-flash-lite")
    endpoint: str = os.environ["SAA_LLM__BASE_URL"]
    if endpoint != "https://generativelanguage.googleapis.com/v1beta/openai/":
        raise ValueError("Only the existing authorized Gemini endpoint is allowed")
    profile: EvaluationProfile = EvaluationProfile(
        model="gemini-3.1-flash-lite",
        endpoint=endpoint,
        max_requests=3,
        network_retries=0,
    )
    context: DesignContext = case_context(
        next(case for case in load_dataset().cases if case.case_id == arguments.case)
    )
    if arguments.variant == "C1":
        context = projected_context(context)
    messages: tuple[StructuredMessage, ...] = design_messages(context)
    if arguments.variant == "P1":
        messages = (StructuredMessage(MessageRole.SYSTEM, REUSE_PROMPT), messages[1])
    if arguments.variant == "P2":
        messages = (
            StructuredMessage(MessageRole.SYSTEM, messages[0].content + " " + DEVIATION_GUIDANCE),
            messages[1],
        )
    schema: type[DesignResponse] = ServingResponse if arguments.variant == "S1" else DesignResponse
    if arguments.variant in {"S2", "S2c"}:
        schema = GoogleServingResponse if arguments.variant == "S2c" else NativeServingResponse
    if arguments.variant in {"S2", "S2c"}:
        profile = EvaluationProfile.model_validate(
            profile.model_dump()
            | {
                "mode": StructuredMode.NATIVE_JSON_SCHEMA,
                "max_requests": 1,
                "correction_retries": 0,
            }
        )
    return ProbeInputs(context, messages, profile, schema, arguments.variant, arguments.case)


async def generate_probe(
    inputs: ProbeInputs, paced: PacedModel, observed: ObservedModel
) -> dict[str, object]:
    messages: tuple[StructuredMessage, ...] = inputs.messages
    original_generator: StructuredOutputGenerator = generator_for(observed, inputs.profile)
    generator: CorrectionProbe = CorrectionProbe(
        observed,
        original_generator.generation_policy,
        original_generator.token_counter,
        original_generator.retry_executor,
        original_generator.technical_execution,
        original_generator.response_decoder,
    )
    generator.variant, generator.model_trace, generator.base_messages = (
        inputs.variant,
        paced,
        messages,
    )
    if inputs.variant in {"A1", "B1"}:
        messages = await asyncio.to_thread(
            seed_correction, inputs.context, messages, inputs.variant, inputs.case_id
        )
    budget: ExecutionBudget = ExecutionBudget(
        inputs.profile.max_requests,
        monotonic() + inputs.profile.deadline,
        inputs.profile.request_timeout,
        network_retries=inputs.profile.network_retries,
        correction_retries=inputs.profile.correction_retries,
    )
    if inputs.variant in {"A1", "B1"}:
        budget.requests = 1
        budget.corrections = 1
    result: DesignResponse | None = None
    failure: str | None = None
    started: float = monotonic()
    try:
        result = await generator.generate(
            StructuredRequest(messages, model_profile(inputs.profile)),
            inputs.schema,
            budget,
            validator=lambda value: validate_design(value, inputs.context),
        )
    except StructuredGenerationFailure as error:
        failure = error.reason.value
    outcome: DesignPreview | None = (
        preview(
            inputs.context,
            result,
            uuid5(PROPOSAL_NAMESPACE, inputs.case_id),
            JsonArchitectureCodec(),
        )
        if result is not None
        else None
    )
    record: dict[str, object] = {
        "version": "reliability-probe-1",
        "variant": inputs.variant,
        "case_id": inputs.case_id,
        "created_at": datetime.now(UTC).isoformat(),
        "profile": inputs.profile.model_dump(mode="json"),
        "pack_json": inputs.context.manifest_json,
        "pack_sha256": inputs.context.input_digest,
        "base_messages_sha256": digest(MESSAGES.dump_json(messages).decode()),
        "schema_sha256": digest(
            json.dumps(inputs.schema.model_json_schema(), ensure_ascii=False, sort_keys=True)
        ),
        "result": result.model_dump(mode="json") if result is not None else None,
        "application_verdict": outcome.status.value if outcome is not None else "not_run",
        "error_code": failure,
        "retry_after": paced.retry_after,
        "attempts": [attempt.model_dump(mode="json") for attempt in observed.attempts],
        "requests": budget.requests,
        "corrections": budget.corrections,
        "elapsed_seconds": monotonic() - started,
    }
    return record


async def run(arguments: argparse.Namespace) -> None:
    inputs: ProbeInputs = await asyncio.to_thread(prepare_inputs, arguments)
    output: Path = arguments.output
    if await asyncio.to_thread(output.exists):
        raise ValueError("Observation already exists; completed runs must never be repeated")
    await asyncio.to_thread(output.parent.mkdir, parents=True, exist_ok=True)
    http_failures: list[dict[str, object]] = []

    async def record_http(response: httpx.Response) -> None:
        if response.status_code >= 400:
            await response.aread()
            http_failures.append(
                {
                    "status": response.status_code,
                    "retry_after": response.headers.get("retry-after"),
                    "body": response.text[:4000],
                }
            )

    async with httpx.AsyncClient(
        trust_env=True, event_hooks={"response": [record_http]}
    ) as async_client:
        with httpx.Client(trust_env=True) as sync_client:
            adapter: LangChainStructuredModel = LangChainStructuredModel(
                ChatOpenAI(
                    model=inputs.profile.model,
                    base_url=inputs.profile.endpoint,
                    api_key=SecretStr(os.environ["SAA_LLM__API_KEY"]),
                    temperature=0,
                    max_retries=0,
                    streaming=False,
                    timeout=60,
                    http_client=sync_client,
                    http_async_client=async_client,
                    http_socket_options=(),
                )
            )
            paced: PacedModel = PacedModel(adapter, arguments.ledger)
            observed: ObservedModel = ObservedModel(paced, inputs.context)
            record: dict[str, object] = await generate_probe(inputs, paced, observed)
            record["http_failures"] = http_failures
            await asyncio.to_thread(
                output.write_text,
                json.dumps(record, ensure_ascii=False, indent=2) + "\n",
            )
            print(
                json.dumps(
                    {
                        key: record[key]
                        for key in (
                            "variant",
                            "case_id",
                            "application_verdict",
                            "error_code",
                            "requests",
                            "elapsed_seconds",
                        )
                    }
                )
            )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--variant",
        choices=("A1", "B1", "C1", "P1", "P2", "S1", "S2", "S2c"),
        required=True,
    )
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
