from dataclasses import dataclass

from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.retry_protocols import RetryExecutor
from solution_architect_ai.application.protocols.outbound.transaction_protocols import (
    TransactionRunner,
)


@dataclass(frozen=True)
class GenerationRuntime:
    capacity: CapacityGate
    execution: TechnicalExecution
    retries: RetryExecutor
    transactions: TransactionRunner
