from dataclasses import dataclass
from datetime import datetime

from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalStatus,
    ProposalView,
    StartProposal,
)


@dataclass(frozen=True)
class ProposalTermination:
    expected_status: ProposalStatus
    status: ProposalStatus
    diagnostic: str


@dataclass(frozen=True)
class ProposalRecord:
    view: ProposalView
    command: StartProposal
    base_json: str
    pins_json: str
    context_json: str
    profile_json: str
    deadline: datetime
    candidate_json: str | None = None
    response_json: str | None = None
    applicability_json: str | None = None
