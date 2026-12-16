"""Bounded live comparison. Request cache avoids charging for identical larger-window plans."""

import argparse
import json
import os
import sys
import time
from hashlib import sha256
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, Field, ValidationError

from solution_architect_ai.application.internal.context.context_models import (
    ContextFragment,
)
from solution_architect_ai.application.internal.models.extraction_output import (
    RequirementsExtraction,
)
from solution_architect_ai.application.internal.prompts.correction import (
    LEGACY_CORRECTION as CORRECTION_PROMPT,
)


class RequestPlan(BaseModel):
    id: str
    messages: list[dict[str, str]]
    fragments: tuple[ContextFragment, ...]
    primary_fragment_ids: list[str] | None
    output_limit: int
    estimate: int


class WindowPlan(BaseModel):
    window: int
    requests: list[RequestPlan]


class Snapshot(BaseModel):
    source: str
    sha256: str
    plans: list[WindowPlan]
    result_schema: dict[str, object] = Field(alias="schema")


class CompletionMessage(BaseModel):
    content: str | None


class Choice(BaseModel):
    message: CompletionMessage
    finish_reason: str | None


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0


class Completion(BaseModel):
    model: str
    choices: list[Choice]
    usage: Usage


TEMPERATURE: Final[float] = 0.2


def execute(plan: RequestPlan, snapshot: Snapshot, output: Path, client: httpx.Client) -> str:
    payload: dict[str, object] = {
        "model": os.environ["SAA_LLM__MODEL"],
        "temperature": TEMPERATURE,
        "messages": plan.messages,
        "max_completion_tokens": plan.output_limit,
        "response_format": {"type": "json_object"},
    }
    key: str = sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    destination: Path = output / "requests" / f"{key}.json"
    if destination.exists():
        cached: dict[str, object] = json.loads(destination.read_text())
        if cached["http_status"] == 200:
            return key
        failures: int = len(list(destination.parent.glob(key + ".failed-*.json")))
        if failures >= 2:
            raise RuntimeError("Two failed retries: stop instead of retrying indefinitely")
        destination.rename(destination.with_name(f"{key}.failed-{failures + 1}.json"))
    if len(list((output / "requests").glob("*.json"))) >= 40:
        raise RuntimeError("Fixed 40-request safety budget exhausted")
    start: float = time.perf_counter()
    response: httpx.Response = client.post("chat/completions", json=payload)
    record: dict[str, object] = {
        "request_hash": key,
        "source_sha256": snapshot.sha256,
        "request": payload,
        "seconds": time.perf_counter() - start,
        "http_status": response.status_code,
    }
    if response.status_code != 200:
        record["error"] = response.text.replace(os.environ["SAA_LLM__API_KEY"], "[redacted]")
    if response.status_code == 200:
        completion: Completion = Completion.model_validate_json(response.content)
        record["response"] = completion.model_dump()
        try:
            value: RequirementsExtraction = RequirementsExtraction.model_validate_json(
                completion.choices[0].message.content or ""
            )
            record["validated"] = value.model_dump(mode="json")
        except ValueError:
            record["validation_failed"] = True
    if response.status_code != 200:
        destination.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        raise RuntimeError(
            f"Provider rejected request: HTTP {response.status_code}; inspect saved sanitized error"
        )
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    sys.stdout.write(f"{snapshot.source} {key[:12]} HTTP {response.status_code}\n")
    return key


def validated_request(
    plan: RequestPlan, snapshot: Snapshot, output: Path, client: httpx.Client
) -> str:
    current: RequestPlan = plan
    previous: str | None = None
    for _attempt in range(3):
        key: str = execute(current, snapshot, output, client)
        path: Path = output / "requests" / f"{key}.json"
        record: dict[str, object] = json.loads(path.read_text())
        if previous:
            record["previous_request"] = previous
            path.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        if "validated" in record:
            return key
        completion: Completion = Completion.model_validate(record["response"])
        try:
            RequirementsExtraction.model_validate_json(completion.choices[0].message.content or "")
            diagnostic: str = "Invalid response"
        except ValidationError as error:
            diagnostic = str(error.errors(include_input=False)[0]["msg"])[:200]
        current = RequestPlan(
            id=plan.id,
            messages=[
                *current.messages,
                {
                    "role": "user",
                    "content": CORRECTION_PROMPT + " Validation diagnostic: " + diagnostic,
                },
            ],
            fragments=plan.fragments,
            primary_fragment_ids=plan.primary_fragment_ids,
            output_limit=plan.output_limit,
            estimate=plan.estimate,
        )
        previous = key
    return key


def main() -> None:
    cli: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--plans", type=Path, required=True)
    cli.add_argument("--output", type=Path, required=True)
    args: argparse.Namespace = cli.parse_args()
    base: str = os.environ["SAA_LLM__BASE_URL"]
    if urlsplit(base).hostname != "generativelanguage.googleapis.com":
        raise ValueError("This frozen experiment is restricted to the configured Gemini endpoint")
    output: Path = args.output
    (output / "requests").mkdir(parents=True, exist_ok=True)
    index: list[dict[str, object]] = []

    class FrozenCorpus(BaseModel):
        sources: dict[str, str]

    frozen: FrozenCorpus = FrozenCorpus.model_validate_json(
        (Path(__file__).parent / "corpus" / "gold.json").read_bytes()
    )
    with httpx.Client(
        base_url=base,
        headers={"Authorization": "Bearer " + os.environ["SAA_LLM__API_KEY"]},
        trust_env=True,
        timeout=180,
    ) as client:
        for filename in sorted(args.plans.glob("*.json")):
            snapshot: Snapshot = Snapshot.model_validate_json(filename.read_bytes())
            if snapshot.sha256 != frozen.sources[snapshot.source]:
                raise ValueError("Source hash differs from the frozen corpus")
            for plan in snapshot.plans:
                keys: list[str] = [
                    validated_request(request, snapshot, output, client)
                    for request in plan.requests
                ]
                index.append(
                    {
                        "arm": filename.stem,
                        "source": snapshot.source,
                        "window": plan.window,
                        "requests": keys,
                    }
                )
                (output / "index.json").write_text(
                    json.dumps(index, ensure_ascii=False, indent=2) + "\n"
                )


if __name__ == "__main__":
    main()
