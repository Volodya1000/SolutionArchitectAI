"""Apply frozen manual judgments; never infer semantic matches from text similarity."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, TypeAdapter

from experiments.document_context.run import Completion, Snapshot, WindowPlan
from solution_architect_ai.application.internal.agents.extraction_result_mapper import verify_result
from solution_architect_ai.application.internal.context.context_models import ContextPart
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.models.outbound.extraction_models import PartResult
from solution_architect_ai.domain.documents import ParsedDocument


class Judgment(BaseModel):
    gold: str | None
    complete: bool
    hallucination: bool = False


class IndexEntry(BaseModel):
    arm: str
    source: str
    window: int
    requests: list[str]


class Trace(BaseModel):
    request_hash: str
    seconds: float
    http_status: int
    validated: RequirementsExtraction | None = None
    previous_request: str | None = None


def ratio(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


@dataclass(frozen=True)
class Performance:
    requests: int
    network_failures: int
    corrections: int
    input_tokens: int
    output_tokens: int
    seconds: float


def performance(key: str, root: Path) -> Performance:
    current: str | None = key
    visited: set[str] = set()
    inputs: int = 0
    outputs: int = 0
    seconds: float = 0
    failures: int = 0
    while current is not None and current not in visited:
        visited.add(current)
        path: Path = root / "requests" / f"{current}.json"
        trace: Trace = Trace.model_validate_json(path.read_bytes())
        body: dict[str, object] = json.loads(path.read_text())
        if "response" in body:
            completion: Completion = Completion.model_validate(body["response"])
            inputs += completion.usage.prompt_tokens
            outputs += completion.usage.completion_tokens
        seconds += trace.seconds
        for path in (root / "requests").glob(current + ".failed-*.json"):
            failure: Trace = Trace.model_validate_json(path.read_bytes())
            failures += 1
            seconds += failure.seconds
        current = trace.previous_request
    return Performance(
        len(visited) + failures, failures, len(visited) - 1, inputs, outputs, seconds
    )


def score_entry(
    entry: IndexEntry, root: Path, judgments: dict[str, dict[str, Judgment]], plans: Path
) -> dict[str, object]:
    snapshot: Snapshot = Snapshot.model_validate_json((plans / f"{entry.arm}.json").read_bytes())
    window: WindowPlan = next(plan for plan in snapshot.plans if plan.window == entry.window)
    matched: set[str] = set()
    complete: set[str] = set()
    predictions: int = 0
    full_predictions: int = 0
    verified: int = 0
    sources: int = 0
    hallucinations: int = 0
    legacy_compatible: int = 0

    class NativeSnapshot(BaseModel):
        parsed: ParsedDocument

    native: NativeSnapshot = NativeSnapshot.model_validate_json(
        (plans / ("main-" + entry.source.rsplit(".", 1)[1] + ".json")).read_bytes()
    )
    usage: list[Performance] = [performance(key, root) for key in entry.requests]
    for key, planned in zip(entry.requests, window.requests, strict=True):
        trace: Trace = Trace.model_validate_json((root / "requests" / f"{key}.json").read_bytes())
        if trace.validated is None:
            continue
        if set(judgments[key]) != {
            str(index) for index in range(len(trace.validated.requirements))
        }:
            raise ValueError("Every prediction needs exactly one manual judgment")
        part: ContextPart = ContextPart(
            planned.id,
            planned.fragments,
            (),
            planned.estimate,
            primary_fragment_ids=frozenset(planned.primary_fragment_ids)
            if planned.primary_fragment_ids
            else None,
        )
        for index, requirement in enumerate(trace.validated.requirements):
            judgment: Judgment = judgments[key][str(index)]
            mapped: PartResult = verify_result(
                RequirementsExtraction(requirements=[requirement], gaps=[], contradictions=[]), part
            )
            if not mapped.requirements:
                continue
            predictions += 1
            if judgment.gold is not None:
                matched.add(judgment.gold)
            hallucinations += judgment.hallucination
            if judgment.complete and judgment.gold is not None:
                full_predictions += 1
                complete.add(judgment.gold)
            for source in mapped.requirements[0].sources:
                sources += 1
                verified += source.status == "verified"
                legacy_compatible += bool(
                    source.quote.strip() and source.quote in native.parsed.text
                )
    precision: float = full_predictions / predictions if predictions else 0
    recall: float = len(complete) / 16
    return {
        "arm": entry.arm,
        "window": entry.window,
        "requests": sum(item.requests for item in usage),
        "network_failures": sum(item.network_failures for item in usage),
        "corrections": sum(item.corrections for item in usage),
        "input_tokens": sum(item.input_tokens for item in usage),
        "output_tokens": sum(item.output_tokens for item in usage),
        "seconds": sum(item.seconds for item in usage),
        "predictions": predictions,
        "matched_gold": len(matched),
        "complete_gold": len(complete),
        "strict_complete_precision": precision,
        "strict_complete_recall": recall,
        "strict_complete_f1": 2 * precision * recall / (precision + recall)
        if precision + recall
        else 0,
        "duplicates": predictions - len(matched),
        "incomplete_predictions": predictions - full_predictions,
        "missing_gold": sorted({f"R{index:02}" for index in range(1, 17)} - matched),
        "sources": sources,
        "verified_in_sent_context": verified,
        "source_validity": ratio(verified, sources),
        "hallucinations": hallucinations,
        "quotes_compatible_with_historical_parse": legacy_compatible,
    }


def main() -> None:
    cli: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--live", type=Path, required=True)
    cli.add_argument("--plans", type=Path, required=True)
    cli.add_argument("--judgments", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args: argparse.Namespace = cli.parse_args()

    entries: list[IndexEntry] = TypeAdapter(list[IndexEntry]).validate_json(
        (args.live / "index.json").read_bytes()
    )
    judgments: dict[str, dict[str, Judgment]] = TypeAdapter(
        dict[str, dict[str, Judgment]]
    ).validate_json(args.judgments.read_bytes())
    results: list[dict[str, object]] = [
        score_entry(entry, args.live, judgments, args.plans) for entry in entries
    ]
    args.output.write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
