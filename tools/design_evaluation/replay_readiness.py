"""Replay final archived payloads through the readiness gate without inference."""

import argparse
import json
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import Final
from uuid import uuid5
from zipfile import ZipFile

from solution_architect_ai.application.internal.architecture.review.preview import (
    preview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredResponse,
)
from solution_architect_ai.infrastructure.llm.response_decoder import decode_response
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.run_models import RunResult
from tools.design_evaluation.runner import PROPOSAL_NAMESPACE, case_context, digest

ARCHIVE: Final[Path] = (
    Path(__file__).resolve().parents[2]
    / "docs/technical/evidence/gemini-reliability-2026-12-02/final-full.zip"
)


def archived_run(case_id: str, repetition: int) -> RunResult:
    with ZipFile(ARCHIVE) as archive:
        return RunResult.model_validate_json(archive.read(f"{case_id}-{repetition}.json"))


def archived_response(run: RunResult) -> DesignResponse:
    if not run.attempts or run.attempts[-1].content is None:
        if run.result is None:
            raise ValueError("The observation has no final response")
        return run.result
    response: DesignResponse = decode_response(
        StructuredResponse(run.attempts[-1].content, run.attempts[-1].finish_reason),
        DesignResponse,
    )
    if response != run.result:
        raise ValueError("Archived final payload and recorded result differ")
    return response


def replay_final(case: EvaluationCase, run: RunResult) -> dict[str, object]:
    context: DesignContext = case_context(case)
    response: DesignResponse = archived_response(run)
    checked: DesignPreview = preview(
        context,
        response,
        uuid5(PROPOSAL_NAMESPACE, run.case_id),
        JsonArchitectureCodec(),
    )
    return {
        "case_id": run.case_id,
        "repetition": run.repetition,
        "pack_matches": context.manifest_json == run.pack_json,
        "pack_sha_matches": digest(context.manifest_json) == run.pack_sha256,
        "input_sha_matches": digest(case.model_payload()) == run.input_sha256,
        "final_payload_sha256": digest(run.attempts[-1].content or "") if run.attempts else None,
        "recorded_verdict": run.application_verdict,
        "replayed_verdict": checked.status.value,
        "candidate_created": checked.candidate is not None,
        "diff_paths": [delta.path for delta in checked.diff],
        "diagnostics": [asdict(issue) for issue in checked.diagnostics],
    }


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    arguments: argparse.Namespace = parser.parse_args()
    cases: tuple[EvaluationCase, ...] = load_dataset().cases
    observations: list[dict[str, object]] = [
        replay_final(case, run)
        for case in cases
        for repetition in range(1, 4)
        if (run := archived_run(case.case_id, repetition)).result is not None
    ]
    payload: dict[str, object] = {
        "archive_sha256": sha256(ARCHIVE.read_bytes()).hexdigest(),
        "new_model_requests": 0,
        "observations": observations,
    }
    arguments.output.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n"
    )


if __name__ == "__main__":
    main()
