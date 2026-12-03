from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import (
    ProposalRecord,
    ProposalTermination,
)
from solution_architect_ai.persistence.proposals.models import ProposalRow


def proposal_record(row: ProposalRow) -> ProposalRecord:
    return ProposalRecord(
        ProposalView.model_validate_json(row.view_json),
        StartProposal.model_validate_json(row.command_json),
        row.base_json,
        row.pins_json,
        row.context_json,
        row.profile_json,
        row.deadline,
        row.candidate_json,
        row.response_json,
        row.applicability_json,
    )


def write_view(row: ProposalRow, view: ProposalView) -> None:
    row.view_json = view.model_dump_json()
    row.state = view.status


def terminate_attempt(row: ProposalRow, termination: ProposalTermination) -> None:
    if row.state != termination.expected_status:
        return
    view: ProposalView = ProposalView.model_validate_json(row.view_json)
    write_view(row, view.with_status(termination.status, diagnostics=(termination.diagnostic,)))
