from dataclasses import dataclass

from solution_architect_ai.application.internal.architecture.proposal_acceptance import (
    ProposalAcceptance,
)
from solution_architect_ai.application.internal.architecture.proposal_applicability import (
    ProposalApplicability,
)


@dataclass(frozen=True)
class ProposalReviewServices:
    acceptance: ProposalAcceptance
    applicability: ProposalApplicability
