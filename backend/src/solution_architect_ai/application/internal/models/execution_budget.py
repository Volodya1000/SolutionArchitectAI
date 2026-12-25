import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from time import monotonic
from uuid import UUID

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.models.outbound.structured_models import BudgetUsage


@dataclass
class ExecutionBudget:
    max_total_requests: int
    deadline: float
    request_timeout: float
    network_retries: int = 1
    correction_retries: int = 1
    cancellation: asyncio.Event | None = None
    requests: int = 0
    network_failures: int = 0
    corrections: int = 0
    on_usage: Callable[[BudgetUsage], Awaitable[None]] | None = None
    proposal_id: UUID | None = None
    sketch_id: UUID | None = None

    def check(self) -> None:
        if self.cancellation is not None and self.cancellation.is_set():
            raise StructuredGenerationFailure(StructuredErrorCode.CANCELLED)
        if monotonic() >= self.deadline:
            raise StructuredGenerationFailure(StructuredErrorCode.DEADLINE_EXCEEDED)

    async def reserve(self) -> None:
        self.check()
        if self.requests >= self.max_total_requests:
            raise StructuredGenerationFailure(StructuredErrorCode.BUDGET_EXHAUSTED)
        self.requests += 1
        await self.observe()

    async def observe(self) -> None:
        if self.on_usage is not None:
            await self.on_usage(BudgetUsage(self.requests, self.network_failures, self.corrections))
