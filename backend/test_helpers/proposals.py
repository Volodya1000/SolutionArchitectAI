from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Final
from uuid import UUID, uuid4

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalDelta,
    ProposalRequirement,
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.codec import encode_model
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from solution_architect_ai.persistence.queries import DEFAULT_TASK_ID
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

WORKSPACE: Final[UUID] = UUID("10000000-0000-4000-8000-000000000004")


def proposal_stores(
    sessions: async_sessionmaker[AsyncSession], actor: ActorContext | None = None
) -> SqlAlchemyStoreContext[SqlAlchemyProposalStore]:
    return SqlAlchemyStoreContext(
        sessions,
        partial(
            SqlAlchemyProposalStore,
            actor=actor or ActorContext.local(DEFAULT_TASK_ID),
            workspace_id=WORKSPACE,
        ),
    )


def proposal_record(
    chat_id: UUID,
    *,
    command: StartProposal | None = None,
    base: ArchitectureModel | None = None,
    task_id: UUID = DEFAULT_TASK_ID,
) -> ProposalRecord:
    proposal_id: UUID = uuid4()
    command = command or StartProposal(
        operation_id=uuid4(),
        request_text="Assign daily sales ingestion and compare a separate worker.",
        expected_version=7,
        expected_digest="a" * 64,
        requirement_id=uuid4(),
        requirement_revision=3,
        view_id=uuid4(),
        confirm_evidence=True,
    )
    created_at: datetime = datetime.now(UTC)
    return ProposalRecord(
        ProposalState.from_view(
            ProposalView(
                proposal_id=proposal_id,
                message_id=proposal_id,
                task_id=task_id,
                chat_id=chat_id,
                parent_proposal_id=command.parent_proposal_id,
                request_text=command.request_text,
                status=ProposalStatus.RUNNING,
                base_version=command.expected_version,
                base_digest=command.expected_digest,
                base_head="b" * 40,
                observed_head="c" * 40,
                input_digest="d" * 64,
                requirement=ProposalRequirement(
                    id=command.requirement_id,
                    revision=command.requirement_revision,
                    code="R-01",
                    title="Daily ingestion",
                    text="Load sales within one minute, except during recovery.",
                    sources=(),
                ),
                view_id=command.view_id,
                author_name="Proposal persistence test architect",
                created_at=created_at,
                feedback=command.feedback,
            )
        ),
        command,
        encode_model(base or ArchitectureModel(WORKSPACE, "Saved proposal base")),
        '{"version":7,"observed_head":"cccccccccccccccccccccccccccccccccccccccc"}',
        '{"request":"daily sales","required_evidence":["R-01","R-06","ARCH-02"]}',
        '{"model":"fake-design","output_limit":2048}',
        created_at + timedelta(seconds=90),
    )


def ready_record(record: ProposalRecord) -> ProposalRecord:
    return replace(
        record,
        state=ProposalState.from_view(
            record.view.model_copy(
                update={
                    "status": ProposalStatus.READY,
                    "rationale": "The ingestion component owns daily sales loading.",
                    "alternative": "A separate worker adds another deployment to maintain.",
                    "candidate_digest": "e" * 64,
                    "review_digest": "f" * 64,
                    "diff": (
                        ProposalDelta(
                            path="/decisions/ingestion",
                            before=None,
                            after="Sales ingestion owns R-01",
                        ),
                    ),
                }
            )
        ),
        candidate_json='{"candidate":"checked immutable candidate"}',
        response_json='{"rationale":"checked immutable model response"}',
    )


def running_record(record: ProposalRecord) -> ProposalRecord:
    return record.with_view(
        ProposalView.started(
            record.state.identity,
            record.state.basis,
            record.state.generation.coverage,
            record.state.generation.model_profile,
        )
    )
