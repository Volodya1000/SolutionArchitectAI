from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.extraction_retry_models import (
    ExtractionRetry,
    ExtractionRetryReceipt,
)
from solution_architect_ai.application.models.outbound.evidence_recovery_models import (
    CorrectedQuestionStep,
)
from solution_architect_ai.application.models.outbound.extraction_retry_models import (
    ExtractionRetrySnapshot,
)


class ExtractionRetryStore(Protocol):
    async def lock_operation(self, operation_id: UUID) -> None: ...
    async def lock_run(self, run_id: UUID) -> None: ...
    async def snapshot(self, run_id: UUID, *, lock: bool = False) -> ExtractionRetrySnapshot: ...
    async def replay(
        self, run_id: UUID, command: ExtractionRetry
    ) -> ExtractionRetryReceipt | None: ...
    async def enqueue(
        self,
        run_id: UUID,
        command: ExtractionRetry,
        previous: ExtractionRetrySnapshot,
        queued: ExtractionView,
        corrected_step: CorrectedQuestionStep | None = None,
    ) -> ExtractionRetryReceipt: ...
