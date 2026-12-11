import json
from datetime import UTC, datetime
from hashlib import sha256
from logging import Logger
from pathlib import Path
from traceback import walk_tb
from typing import Final, Literal, TypedDict
from uuid import UUID

from pydantic import BaseModel, JsonValue

from solution_architect_ai.application.errors.proposal_errors import (
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalReceipt,
    ProposalStatus,
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalTermination
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)

DEADLINE_EXCEEDED: Final[str] = "deadline_exceeded"
DEADLINE_TERMINATION: Final[ProposalTermination] = ProposalTermination(
    ProposalStatus.RUNNING, ProposalStatus.FAILED, DEADLINE_EXCEEDED
)
RESTART_TERMINATION: Final[ProposalTermination] = ProposalTermination(
    ProposalStatus.RUNNING,
    ProposalStatus.INTERRUPTED,
    "Выполнение прервано перезапуском. Запросите новый вариант.",
)


def deadline_termination(deadline: datetime, now: datetime) -> ProposalTermination | None:
    return DEADLINE_TERMINATION if deadline <= now else None


async def recover_proposals(
    context: StoreContext[ProposalStore], *, expired_only: bool = False
) -> None:
    termination: ProposalTermination = DEADLINE_TERMINATION if expired_only else RESTART_TERMINATION
    cutoff: datetime | None = datetime.now(UTC) if expired_only else None
    store: ProposalStore
    async with context.open() as store:
        await store.recover(termination, expired_before=cutoff)


_TRANSITIONS: Final[dict[ProposalStatus, dict[ProposalAction, ProposalStatus]]] = {
    ProposalStatus.RUNNING: {ProposalAction.CANCEL: ProposalStatus.CANCELLED},
    ProposalStatus.READY: {
        ProposalAction.REJECT: ProposalStatus.REJECTED,
        ProposalAction.REVISE: ProposalStatus.SUPERSEDED,
        ProposalAction.ACCEPT: ProposalStatus.ACCEPTED,
    },
    ProposalStatus.NEEDS_INPUT: {ProposalAction.REVISE: ProposalStatus.SUPERSEDED},
    ProposalStatus.INVALID: {ProposalAction.REVISE: ProposalStatus.SUPERSEDED},
    ProposalStatus.STALE: {ProposalAction.REVISE: ProposalStatus.SUPERSEDED},
    ProposalStatus.FAILED: {ProposalAction.REVISE: ProposalStatus.SUPERSEDED},
    ProposalStatus.INTERRUPTED: {ProposalAction.REVISE: ProposalStatus.SUPERSEDED},
    ProposalStatus.CANCELLED: {ProposalAction.REVISE: ProposalStatus.SUPERSEDED},
}


def require_transition(state: ProposalStatus, action: ProposalAction) -> ProposalStatus:
    target: ProposalStatus | None = _TRANSITIONS.get(state, {}).get(action)
    if target is None:
        raise ProposalFailure(
            ProposalErrorCode.STATE_CONFLICT, "Предложение уже решено или действие недоступно"
        )
    return target


def proposal_actions(
    state: ProposalStatus, *, write: bool, accept: bool = False
) -> tuple[ProposalAction, ...]:
    return tuple(
        action
        for action in _TRANSITIONS.get(state, {})
        if write and (action != ProposalAction.ACCEPT or accept)
    )


def proposal_receipt(view: ProposalView) -> ProposalReceipt:
    return ProposalReceipt(
        proposal_id=view.proposal_id,
        chat_id=view.chat_id,
        parent_proposal_id=view.parent_proposal_id,
        status=view.status,
    )


class CommandDigestEnvelope(TypedDict):
    namespace: Literal["architecture-proposal/v1"]
    actor_id: str
    task_id: str
    chat_id: str
    action: str
    command: dict[str, JsonValue]


def log_proposal_failure(logger: Logger, error: BaseException, proposal_id: UUID | None) -> None:
    frames: tuple[str, ...] = tuple(
        f"{Path(frame.f_code.co_filename).name}:{line}:{frame.f_code.co_name}"
        for frame, line in walk_tb(error.__traceback__)
    )
    logger.error(
        "proposal_execution_failed proposal_id=%s error_class=%s frames=%s",
        proposal_id,
        type(error).__name__,
        frames,
    )


def command_digest(
    actor_id: UUID, task_id: UUID, chat_id: UUID, action: str, command: BaseModel
) -> str:
    body: dict[str, JsonValue] = command.model_dump(mode="json")
    if isinstance(command, StartProposal) and command.data_subject_id is None:
        del body["data_subject_id"]
    if isinstance(command, StartProposal) and command.interaction_subject_id is None:
        del body["interaction_subject_id"]
    if isinstance(command, StartProposal) and command.design_scope == "component_responsibility":
        del body["design_scope"]
    if isinstance(command, StartProposal) and command.source_sketch_id is None:
        # Preserve receipts recorded before sketch handoff was introduced.
        del body["source_sketch_id"]
    if isinstance(command, StartProposal) and command.expected_base_head is None:
        # Requests issued before HEAD confirmation must still match their journal entry.
        del body["expected_base_head"], body["expected_observed_head"]
    envelope: CommandDigestEnvelope = {
        "namespace": "architecture-proposal/v1",
        "actor_id": str(actor_id),
        "task_id": str(task_id),
        "chat_id": str(chat_id),
        "action": action,
        "command": body,
    }
    return sha256(
        json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()
