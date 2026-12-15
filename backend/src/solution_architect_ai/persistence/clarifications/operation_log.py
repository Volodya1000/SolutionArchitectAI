import json
from hashlib import sha256
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.clarification_errors import (
    ClarificationConflict as Conflict,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    require_clarification_writer,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    CommandResult,
    DecisionResult,
)
from solution_architect_ai.persistence.clarifications.clarification_models import (
    ClarificationOperationRow,
)
from solution_architect_ai.persistence.operation_scope import guard_operation_scope


def command_digest(kind: str, target: UUID, command: BaseModel) -> str:
    payload: dict[str, object] = command.model_dump(mode="json")
    if isinstance(command, AnswerClarification):
        for field in ("scope", "open_remainder"):
            if payload.get(field) is None:
                payload.pop(field, None)
    return sha256(
        json.dumps(
            {"kind": kind, "target": str(target), "command": payload},
            sort_keys=True,
        ).encode()
    ).hexdigest()


class ClarificationOperationLog:
    def __init__(self, session: AsyncSession, actor: ActorContext) -> None:
        self.session: AsyncSession = session
        self.actor: ActorContext = actor

    async def replay(
        self, operation_id: UUID, kind: str, target: UUID, command: BaseModel
    ) -> str | None:
        require_clarification_writer(self.actor)
        digest: str = command_digest(kind, target, command)
        await self.session.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"{self.actor.task_id}:{operation_id}"},
        )
        row: ClarificationOperationRow | None = await self.session.get(
            ClarificationOperationRow, (self.actor.task_id, operation_id)
        )
        if row is not None:
            if row.digest != digest:
                raise Conflict("operation_payload_changed")
            return row.result_json
        await guard_operation_scope(
            self.session,
            "clarification",
            operation_id,
            select(ClarificationOperationRow.operation_id).where(
                ClarificationOperationRow.operation_id == operation_id,
                ClarificationOperationRow.task_id != self.actor.task_id,
            ),
        )
        return None

    def record(
        self, kind: str, target: UUID, command: BaseModel, result: DecisionResult | CommandResult
    ) -> None:
        self.session.add(
            ClarificationOperationRow(
                task_id=self.actor.task_id,
                operation_id=result.operation_id,
                digest=command_digest(kind, target, command),
                kind=kind,
                result_json=result.model_dump_json(),
            )
        )
