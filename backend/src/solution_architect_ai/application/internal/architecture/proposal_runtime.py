from dataclasses import dataclass

from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalExecutor


@dataclass(frozen=True)
class ProposalRuntime:
    agent: ArchitectureDesignAgent
    profile: ModelProfile
    profile_json: str
    executor: ProposalExecutor
    capacity: CapacityGate
    execution: TechnicalExecution
    deadline_seconds: float
    request_timeout: float
    max_total_requests: int
    network_retries: int
    correction_retries: int
    repository_lock: RepositoryLock
