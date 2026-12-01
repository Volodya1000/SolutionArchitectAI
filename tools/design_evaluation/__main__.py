import argparse
import asyncio
import os
import subprocess  # nosec B404 - Read application Git identity only.
from pathlib import Path
from typing import Final

import httpx
from langchain_openai import ChatOpenAI
from pydantic import ValidationError

from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.infrastructure.llm.structured_model import LangChainStructuredModel
from tools.design_evaluation.dataset import (
    DATASET_ROOT,
    EvaluationCase,
    EvaluationDataset,
    load_dataset,
)
from tools.design_evaluation.run_models import EvaluationProfile, EvaluationReport, RunResult
from tools.design_evaluation.runner import evaluate_case, evaluation_report
from tools.structured_smoke import validate_url

ROOT: Final[Path] = Path(__file__).resolve().parents[2]


class EvaluationArguments(argparse.Namespace):
    dataset: Path
    output_dir: Path
    real: bool
    base_url: str | None
    model: str | None
    mode: StructuredMode
    repetitions: int
    context_window: int
    output_limit: int
    service_tokens: int
    temperature: float
    seed: int | None
    request_timeout: float
    deadline: float
    max_requests: int
    network_retries: int
    correction_retries: int
    model_revision: str
    quantization: str
    runtime: str
    hardware: str
    thinking: str


def application_sha() -> str:
    try:
        result: subprocess.CompletedProcess[str] = subprocess.run(  # nosec B603 B607
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            capture_output=True,
            check=True,
            timeout=5,
            text=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unavailable"


def parser_for_evaluation() -> argparse.ArgumentParser:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(
        description="Validate frozen synthetic design inputs; opt in to real production-agent calls."
    )
    parser.add_argument("--dataset", type=Path, default=DATASET_ROOT)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--real", action="store_true")
    parser.add_argument("--base-url")
    parser.add_argument("--model")
    parser.add_argument(
        "--mode",
        type=StructuredMode,
        choices=list(StructuredMode),
        default=StructuredMode.JSON_TEXT,
    )
    parser.add_argument("--repetitions", type=int, default=3)
    parser.add_argument("--context-window", type=int, default=65536)
    parser.add_argument("--output-limit", type=int, default=4096)
    parser.add_argument("--service-tokens", type=int, default=256)
    parser.add_argument("--temperature", type=float, default=0.0)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--request-timeout", type=float, default=60.0)
    parser.add_argument("--deadline", type=float, default=180.0)
    parser.add_argument("--max-requests", type=int, default=4)
    parser.add_argument("--network-retries", type=int, default=1)
    parser.add_argument("--correction-retries", type=int, default=2)
    parser.add_argument("--model-revision", default="unavailable")
    parser.add_argument("--quantization", default="unavailable")
    parser.add_argument("--runtime", default="unavailable")
    parser.add_argument("--hardware", default="unavailable")
    parser.add_argument("--thinking", default="unavailable; controlled by the model server")
    return parser


def configured_profile(args: EvaluationArguments) -> EvaluationProfile:
    if not args.base_url or not args.model:
        raise ValueError("--real requires an explicit --base-url and --model")
    return EvaluationProfile(
        endpoint=validate_url(args.base_url),
        model=args.model,
        mode=args.mode,
        context_window=args.context_window,
        output_limit=args.output_limit,
        service_tokens=args.service_tokens,
        temperature=args.temperature,
        seed=args.seed,
        request_timeout=args.request_timeout,
        deadline=args.deadline,
        max_requests=args.max_requests,
        network_retries=args.network_retries,
        correction_retries=args.correction_retries,
        model_revision=args.model_revision,
        quantization=args.quantization,
        runtime=args.runtime,
        hardware=args.hardware,
        thinking=args.thinking,
    )


def write_report(output: Path, report: EvaluationReport) -> None:
    (output / "report.json").write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8")


async def real_series(
    dataset: EvaluationDataset,
    profile: EvaluationProfile,
    report: EvaluationReport,
    output: Path,
    repetitions: int,
) -> EvaluationReport:
    if profile.endpoint is None:
        raise ValueError("A real evaluation requires an explicit endpoint")
    runs: list[RunResult] = []
    with httpx.Client(trust_env=False, follow_redirects=False) as sync_client:
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False) as client:
            chat_model: ChatOpenAI = ChatOpenAI(
                model=profile.model,
                base_url=profile.endpoint,
                api_key=os.environ.get("SAA_EVALUATION_API_KEY", "local-design-evaluation"),
                temperature=profile.temperature,
                seed=profile.seed,
                max_completion_tokens=profile.output_limit,
                timeout=profile.request_timeout,
                max_retries=0,
                streaming=False,
                stream_usage=False,
                http_client=sync_client,
                http_async_client=client,
                http_socket_options=(),
            )
            adapter: LangChainStructuredModel = LangChainStructuredModel(chat_model)
            case: EvaluationCase
            repetition: int
            for case in dataset.cases:
                for repetition in range(1, repetitions + 1):
                    result: RunResult = await evaluate_case(case, profile, adapter, repetition)
                    with (output / f"{case.case_id}-{repetition}.json").open(
                        "x", encoding="utf-8"
                    ) as handle:
                        handle.write(result.model_dump_json(indent=2) + "\n")
                    runs.append(result)
                    report = EvaluationReport.model_validate(
                        {
                            **report.model_dump(),
                            "runs": tuple(runs),
                            "model_calls": sum(len(item.attempts) for item in runs),
                        }
                    )
                    write_report(output, report)
                    print(
                        f"{case.case_id}/{repetition}: model_attempts={len(result.attempts)} application={result.application_verdict} error={result.error_code}",
                        flush=True,
                    )
    return report


def main() -> None:
    parser: argparse.ArgumentParser = parser_for_evaluation()
    args: EvaluationArguments = parser.parse_args(namespace=EvaluationArguments())
    if not 1 <= args.repetitions <= 10:
        parser.error("--repetitions must be between 1 and 10; full pilot evaluation uses 3")
    profile: EvaluationProfile | None = None
    if args.real:
        try:
            profile = configured_profile(args)
        except (ValueError, ValidationError) as error:
            parser.error(str(error))
    dataset: EvaluationDataset = load_dataset(args.dataset)
    repetitions: int = args.repetitions if profile is not None else 0
    report: EvaluationReport = evaluation_report(dataset, application_sha(), profile, repetitions)
    args.output_dir.mkdir(parents=True, exist_ok=False)
    write_report(args.output_dir, report)
    if profile is not None:
        report = asyncio.run(real_series(dataset, profile, report, args.output_dir, repetitions))
    print(
        f"{report.mode}: cases={len(report.cases)} model_attempts={report.model_calls}; semantic_acceptance=open; report={args.output_dir / 'report.json'}"
    )
    if any(run.error_code is not None for run in report.runs):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
