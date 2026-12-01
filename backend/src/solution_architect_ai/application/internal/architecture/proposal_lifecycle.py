import json
from hashlib import sha256
from typing import Final
from uuid import UUID

from pydantic import BaseModel

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure

_TRANSITIONS: Final[dict[str, dict[str, str]]] = {
    "running": {"cancel": "cancelled"},
    "ready": {"reject": "rejected", "revise": "superseded", "accept": "accepted"},
    "needs_input": {"revise": "superseded"},
    "invalid": {"revise": "superseded"},
    "stale": {"revise": "superseded"},
    "failed": {"revise": "superseded"},
    "interrupted": {"revise": "superseded"},
    "cancelled": {"revise": "superseded"},
}


def require_transition(state: str, action: str) -> str:
    target: str | None = _TRANSITIONS.get(state, {}).get(action)
    if target is None:
        raise ArchitectureFailure(
            "proposal_state_conflict", "Предложение уже решено или действие недоступно"
        )
    return target


def proposal_actions(state: str, *, write: bool, accept: bool = False) -> tuple[str, ...]:
    return tuple(
        action for action in _TRANSITIONS.get(state, {}) if write and (action != "accept" or accept)
    )


def command_digest(
    actor_id: UUID, task_id: UUID, chat_id: UUID, action: str, command: BaseModel
) -> str:
    envelope: dict[str, object] = {
        "namespace": "architecture-proposal/v1",
        "actor_id": str(actor_id),
        "task_id": str(task_id),
        "chat_id": str(chat_id),
        "action": action,
        "command": command.model_dump(mode="json"),
    }
    return sha256(
        json.dumps(envelope, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    ).hexdigest()
