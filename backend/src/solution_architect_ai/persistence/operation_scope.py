from uuid import UUID

from sqlalchemy import Select, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from solution_architect_ai.application.errors.chat_errors import Conflict


async def guard_operation_scope(
    session: AsyncSession, namespace: str, operation_id: UUID, foreign_operation: Select[UUID]
) -> None:
    """Serialize new intents and reject a command key already owned by another task."""
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"{namespace}:{operation_id}"},
    )
    if await session.scalar(select(foreign_operation.exists())):
        raise Conflict("operation_scope_mismatch")
