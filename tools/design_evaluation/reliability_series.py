"""Run frozen production-agent observations sequentially; preserve and resume completed runs."""

import argparse
import asyncio
import json
import os
import subprocess  # nosec B404 - Read the tested commit identity.
from dataclasses import replace
from pathlib import Path
from time import time
from typing import Final
from uuid import uuid5

import httpx
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, JsonValue, SecretStr, TypeAdapter

from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    ProposalTextFields,
    proposal_text_fields,
)
from solution_architect_ai.application.internal.architecture.review.preview import (
    preview,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.infrastructure.llm.structured_model import (
    LangChainStructuredModel,
)
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import (
    EvaluationCase,
    EvaluationDataset,
    load_dataset,
)
from tools.design_evaluation.reliability_controls import control_case
from tools.design_evaluation.reliability_transport import PacedModel
from tools.design_evaluation.run_models import (
    EvaluationProfile,
    EvaluationReport,
    RunResult,
)
from tools.design_evaluation.runner import (
    PROPOSAL_NAMESPACE,
    ObservedModel,
    case_context,
    digest,
    evaluate_case,
    evaluation_report,
)

JSON: Final[TypeAdapter[JsonValue]] = TypeAdapter(JsonValue)


class DurableObservedModel(ObservedModel):
    output: Path

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        try:
            return await super().invoke(request, schema)
        finally:
            await asyncio.to_thread(
                self.output.write_text,
                "[" + ",".join(item.model_dump_json() for item in self.attempts) + "]\n",
            )


def tested_sha() -> str:
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], capture_output=True, check=True, text=True
    ).stdout.strip()  # nosec B603 B607 - Fixed read-only argv.


def series_profile() -> EvaluationProfile:
    if os.environ.get("SAA_LLM__MODEL") != "gemini-3.1-flash-lite":
        raise ValueError("Model substitution is forbidden")
    endpoint: str = os.environ["SAA_LLM__BASE_URL"]
    if endpoint != "https://generativelanguage.googleapis.com/v1beta/openai/":
        raise ValueError("Only the existing authorized endpoint is allowed")
    return EvaluationProfile(
        model="gemini-3.1-flash-lite",
        endpoint=endpoint,
        runtime="Google Gemini API via inherited Cloud proxy",
        hardware="provider managed",
        max_requests=3,
        network_retries=0,
        correction_retries=2,
    )


def control_context(case: EvaluationCase) -> DesignContext:
    context: DesignContext = case_context(case)
    value: JsonValue = JSON.validate_json(context.manifest_json)
    assert isinstance(value, dict)
    aliases: JsonValue = value["aliases"]
    assert isinstance(aliases, list)
    value["aliases"] = list(reversed(aliases))
    payload: str = JSON.dump_json(value).decode()
    return replace(context, manifest_json=payload, input_digest=digest(payload))


async def one_run(
    case: EvaluationCase,
    repetition: int,
    profile: EvaluationProfile,
    paced: PacedModel,
    arguments: argparse.Namespace,
) -> RunResult:
    path: Path = arguments.output / f"{case.case_id}-{repetition}.json"
    context: DesignContext = control_context(case) if arguments.controls else case_context(case)
    completed: RunResult | None = await asyncio.to_thread(
        completed_run, path, case, repetition, context
    )
    if completed is not None:
        return completed
    wire: Path = path.with_suffix(".attempts.json")
    if await asyncio.to_thread(wire.exists):
        raise ValueError(
            "An interrupted observation has durable attempts; inspect it instead of repeating calls"
        )
    observed: DurableObservedModel = DurableObservedModel(paced, context)
    observed.output = wire
    result: RunResult = await evaluate_case(case, profile, observed, repetition, context)
    await asyncio.to_thread(path.write_text, result.model_dump_json(indent=2) + "\n")
    await asyncio.to_thread(save_presentation, path, result, context)
    print(
        json.dumps(
            {
                "case": result.case_id,
                "repetition": repetition,
                "verdict": result.application_verdict,
                "error": result.error_code,
                "calls": len(result.attempts),
            }
        ),
        flush=True,
    )
    return result


def save_presentation(path: Path, observation: RunResult, context: DesignContext) -> None:
    if observation.result is None:
        return
    checked: DesignPreview = preview(
        context,
        observation.result,
        uuid5(PROPOSAL_NAMESPACE, f"{observation.case_id}/{observation.repetition}"),
        JsonArchitectureCodec(),
    )
    fields: ProposalTextFields = proposal_text_fields(observation.result.result, checked, context)
    path.with_suffix(".presentation.json").write_text(
        json.dumps(fields, ensure_ascii=False, indent=2) + "\n"
    )


async def execute(
    dataset: EvaluationDataset,
    paced: PacedModel,
    profile: EvaluationProfile,
    arguments: argparse.Namespace,
) -> None:
    report: EvaluationReport = await asyncio.to_thread(series_report, dataset, profile, arguments)
    runs: list[RunResult] = []
    cases: tuple[EvaluationCase, ...] = selected_cases(dataset, arguments.controls)
    for original in cases:
        case: EvaluationCase = await prepared_case(original, arguments)
        for repetition in range(1, 2 if arguments.controls else 4):
            completed: bool = await asyncio.to_thread(
                (arguments.output / f"{case.case_id}-{repetition}.json").exists
            )
            result: RunResult = await one_run(case, repetition, profile, paced, arguments)
            runs.append(result)
            await write_report(report, runs, arguments.output)
            if await pause_on_rate_limit(result, completed, paced, arguments.output):
                return


async def run(arguments: argparse.Namespace) -> None:
    profile: EvaluationProfile = series_profile()
    dataset: EvaluationDataset = await asyncio.to_thread(load_dataset)
    await asyncio.to_thread(arguments.output.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(check_rate_limit_resume, arguments)
    async with httpx.AsyncClient(trust_env=True) as asynchronous:
        with httpx.Client(trust_env=True) as synchronous:
            adapter: LangChainStructuredModel = LangChainStructuredModel(
                ChatOpenAI(
                    model=profile.model,
                    base_url=profile.endpoint,
                    api_key=SecretStr(os.environ["SAA_LLM__API_KEY"]),
                    temperature=0,
                    max_retries=0,
                    streaming=False,
                    timeout=60,
                    http_client=synchronous,
                    http_async_client=asynchronous,
                    http_socket_options=(),
                )
            )
            await execute(dataset, PacedModel(adapter, arguments.ledger), profile, arguments)


def completed_run(
    path: Path, case: EvaluationCase, repetition: int, context: DesignContext
) -> RunResult | None:
    if not path.exists():
        return None
    result: RunResult = RunResult.model_validate_json(path.read_bytes())
    if (result.case_id, result.repetition, result.input_sha256, result.pack_sha256) != (
        case.case_id,
        repetition,
        digest(case.model_payload()),
        context.input_digest,
    ):
        raise ValueError("Completed observation belongs to a different input or variant")
    return result


def series_report(
    dataset: EvaluationDataset, profile: EvaluationProfile, arguments: argparse.Namespace
) -> EvaluationReport:
    path: Path = arguments.output / "report.json"
    if path.exists():
        existing: EvaluationReport = EvaluationReport.model_validate_json(path.read_bytes())
        if existing.application_sha != tested_sha() or existing.profile != profile:
            raise ValueError("Resume requires the same frozen application SHA and profile")
        return existing
    report: EvaluationReport = evaluation_report(
        dataset, tested_sha(), profile, 1 if arguments.controls else 3
    )
    if arguments.controls:
        report = EvaluationReport.model_validate(
            report.model_dump()
            | {
                "cases": (),
                "notes": (
                    *report.notes,
                    "Held-out controls: exact transformed inputs and identities are in individual runs and input artifacts; original annotation sources require the exported ID mapping.",
                ),
            }
        )
    return report


def check_rate_limit_resume(arguments: argparse.Namespace) -> None:
    checkpoint: Path = arguments.output / "rate-limit.json"
    if not checkpoint.exists():
        return
    state: JsonValue = JSON.validate_json(checkpoint.read_text())
    if not isinstance(state, dict):
        raise ValueError("Invalid rate-limit checkpoint")
    not_before: JsonValue = state.get("retry_not_before", 0)
    if (
        not arguments.resume_after_rate_limit
        or not isinstance(not_before, (int, float))
        or time() < not_before
    ):
        raise ValueError(
            "Rate-limited series is paused; honor Retry-After and explicitly use --resume-after-rate-limit to continue only uncompleted observations"
        )


def selected_cases(dataset: EvaluationDataset, controls: bool) -> tuple[EvaluationCase, ...]:
    if not controls:
        return dataset.cases
    return tuple(case for case in dataset.cases if case.case_id in {"DR-02", "DR-07", "DR-09"})


async def write_report(report: EvaluationReport, runs: list[RunResult], output: Path) -> None:
    current: EvaluationReport = EvaluationReport.model_validate(
        report.model_dump()
        | {"runs": tuple(runs), "model_calls": sum(len(item.attempts) for item in runs)}
    )
    await asyncio.to_thread(
        (output / "report.json").write_text, current.model_dump_json(indent=2) + "\n"
    )


async def pause_on_rate_limit(
    result: RunResult, completed: bool, paced: PacedModel, output: Path
) -> bool:
    if result.error_code != "rate_limited" or completed:
        return False
    await asyncio.to_thread(
        (output / "rate-limit.json").write_text,
        json.dumps(
            {
                "retry_after": paced.retry_after,
                "retry_not_before": time() + (paced.retry_after or 0),
                "completed": f"{result.case_id}-{result.repetition}",
                "policy": "Stopped; do not repeat this observation. Inspect quota before resuming remaining runs.",
            }
        ),
    )
    return True


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--controls", action="store_true")
    parser.add_argument("--resume-after-rate-limit", action="store_true")
    asyncio.run(run(parser.parse_args()))


async def prepared_case(original: EvaluationCase, arguments: argparse.Namespace) -> EvaluationCase:
    if arguments.controls:
        return await asyncio.to_thread(
            control_case, original, arguments.output / f"{original.case_id}-input.json"
        )
    return original


if __name__ == "__main__":
    main()
