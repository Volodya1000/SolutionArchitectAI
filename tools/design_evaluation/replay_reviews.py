"""Build review envelopes from archived responses on a specified application checkout.

These are in-memory replay records, not historical database records or new model
outputs. Run with the baseline backend/src first on PYTHONPATH to capture the
pre-fix acceptance behavior; current code deliberately refuses these responses.
"""

import argparse
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final
from uuid import UUID, uuid5
from zipfile import ZIP_DEFLATED, ZipFile

from pydantic import TypeAdapter

from solution_architect_ai.application.internal.architecture.proposals.proposal_acceptance_validation import (
    validated_candidate,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_mapping import (
    preview_view,
    requirement_view,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    VerifiedProposalBase,
)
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
from solution_architect_ai.application.internal.models.proposal_state import (
    ProposalState,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import (
    ProposalRecord,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.replay_readiness import archived_response, archived_run
from tools.design_evaluation.run_models import RunResult
from tools.design_evaluation.runner import PROPOSAL_NAMESPACE, case_context, digest

RECORD: Final[TypeAdapter[ProposalRecord]] = TypeAdapter(ProposalRecord)
PINS: Final[TypeAdapter[ProposalBasePins]] = TypeAdapter(ProposalBasePins)


def review_envelope(case: EvaluationCase, run: RunResult) -> ProposalRecord:
    context: DesignContext = case_context(case)
    response: DesignResponse = archived_response(run)
    proposal_id: UUID = uuid5(PROPOSAL_NAMESPACE, f"readiness-review/{run.repetition}")
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    checked: DesignPreview = preview(context, response, proposal_id, codec)
    if checked.status != "ready" or checked.candidate is None:
        raise ValueError("Baseline response no longer produces a ready candidate")
    pins: ProposalBasePins = ProposalBasePins(
        1,
        digest(codec.encode(case.model)),
        "a" * 40,
        "a" * 40,
        "a" * 40,
        "a" * 40,
        "a" * 40,
        (context.requirement_ref,),
    )
    command: StartProposal = StartProposal(
        operation_id=uuid5(proposal_id, "start"),
        request_text=context.request_text,
        expected_version=1,
        expected_digest=pins.digest,
        requirement_id=context.requirement_ref.id,
        requirement_revision=context.requirement_ref.revision,
        view_id=context.view_id,
        confirm_evidence=True,
    )
    requirement: Requirement = next(
        item for item in case.model.requirements if item.id == context.requirement_ref.id
    )
    now: datetime = datetime(2026, 12, 3, 16, tzinfo=UTC)
    initial: ProposalView = ProposalView(
        proposal_id=proposal_id,
        message_id=proposal_id,
        task_id=case.input.task_id,
        chat_id=case.input.chat_id,
        parent_proposal_id=None,
        request_text=context.request_text,
        status=ProposalStatus.RUNNING,
        base_version=1,
        base_digest=pins.digest,
        base_head="a" * 40,
        observed_head="a" * 40,
        input_digest=context.input_digest,
        requirement=requirement_view(requirement),
        view_id=context.view_id,
        author_name="Synthetic archive replay envelope",
        created_at=now,
    )
    pins_json: str = PINS.dump_json(pins).decode()
    record: ProposalRecord = ProposalRecord(
        ProposalState.from_view(preview_view(initial, response, checked, pins_json, context)),
        command,
        codec.encode(case.model),
        pins_json,
        context.manifest_json,
        "{}",
        now + timedelta(days=1),
        codec.encode(checked.candidate),
        response.model_dump_json(),
    )
    accepted: ArchitectureModel = validated_candidate(
        record, VerifiedProposalBase(case.model, pins), codec
    )
    if codec.encode(accepted) != record.candidate_json:
        raise ValueError("Baseline acceptance did not reproduce the candidate")
    return record


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    arguments: argparse.Namespace = parser.parse_args()
    case: EvaluationCase = load_dataset().cases[5]
    records: tuple[ProposalRecord, ...] = tuple(
        review_envelope(case, archived_run(case.case_id, repetition)) for repetition in range(1, 4)
    )
    archive: ZipFile
    with ZipFile(arguments.output, "w", compression=ZIP_DEFLATED) as archive:
        repetition: int
        record: ProposalRecord
        for repetition, record in enumerate(records, 1):
            archive.writestr(f"DR-06-{repetition}.json", RECORD.dump_json(record))
    print(
        "Three archived payloads produce ready previews and revalidate for acceptance on baseline."
    )


if __name__ == "__main__":
    main()
