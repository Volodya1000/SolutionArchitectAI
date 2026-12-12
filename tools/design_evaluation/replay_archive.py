"""Read-only replay of the immutable synthetic series; never calls a model."""

import argparse
import json
from pathlib import Path
from uuid import uuid5
from zipfile import ZipFile

from solution_architect_ai.application.errors.structured_errors import (
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.architecture.review.preview import (
    preview,
)
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredResponse,
)
from solution_architect_ai.infrastructure.llm.response_decoder import decode_response
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.run_models import AttemptResult, RunResult
from tools.design_evaluation.runner import PROPOSAL_NAMESPACE, case_context, digest


def replay(run: RunResult, case: EvaluationCase) -> dict[str, object]:
    context: DesignContext = case_context(case)
    attempts: list[dict[str, object]] = [
        replay_attempt(attempt, context, case.case_id) for attempt in run.attempts
    ]
    return {
        "case_id": run.case_id,
        "repetition": run.repetition,
        "pack_reproduced": context.manifest_json == run.pack_json,
        "pack_sha_matches": digest(run.pack_json) == run.pack_sha256,
        "input_sha_matches": digest(case.model_payload()) == run.input_sha256,
        "recorded_verdict": run.application_verdict,
        "recorded_error": run.error_code,
        "attempts": attempts,
    }


def replay_attempt(
    attempt: AttemptResult, context: DesignContext, case_id: str
) -> dict[str, object]:
    result: dict[str, object] = {
        "attempt": attempt.attempt,
        "messages_sha_matches": digest(attempt.messages_json) == attempt.prompt_sha256,
        "schema_sha_matches": digest(attempt.schema_document) == attempt.schema_sha256,
        "decoder": None,
        "domain": None,
        "preview": None,
        "recorded_error": attempt.error_code,
        "recorded_detail": attempt.error_detail,
    }
    if attempt.content is None:
        return result
    try:
        value: DesignResponse = decode_response(
            StructuredResponse(text=attempt.content, finish_reason=attempt.finish_reason),
            DesignResponse,
        )
    except StructuredGenerationFailure as error:
        result["decoder"] = f"{error.reason}: {error.diagnostic}"
        return result
    try:
        validate_design(value, context)
    except EvidenceValidationFailure as error:
        result["domain"] = f"{error.field_path}: {error.reason}"
    result["preview"] = preview(
        context, value, uuid5(PROPOSAL_NAMESPACE, case_id), JsonArchitectureCodec()
    ).status.value
    return result


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("output", type=Path)
    arguments: argparse.Namespace = parser.parse_args()
    cases: dict[str, EvaluationCase] = {case.case_id: case for case in load_dataset().cases}
    observations: list[dict[str, object]] = []
    with ZipFile(arguments.archive) as archive:
        for name in sorted(archive.namelist()):
            if name.startswith("DR-") and name.endswith(".json"):
                run: RunResult = RunResult.model_validate_json(archive.read(name))
                observations.append(replay(run, cases[run.case_id]))
    arguments.output.write_text(json.dumps(observations, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
