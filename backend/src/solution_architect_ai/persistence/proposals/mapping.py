from pydantic import TypeAdapter

from solution_architect_ai.application.errors.chat_errors import StoredDataCorrupt
from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.first_design import (
    FirstDesignBasis,
    StartDialogue,
    StartFirstDesign,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalView,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import (
    ProposalRecord,
    ProposalTermination,
)
from solution_architect_ai.domain.proposals import ProposalTransition
from solution_architect_ai.persistence.proposals.models import ProposalRow
from solution_architect_ai.persistence.stored_data import read_stored_json, read_stored_json_value


def proposal_record(row: ProposalRow) -> ProposalRecord:
    failure: StoredDataCorrupt = StoredDataCorrupt("proposal_snapshot_corrupt")
    view: ProposalView = read_stored_json(ProposalView, row.view_json, failure=failure)
    command: StartProposal | StartFirstDesign | StartDialogue = read_stored_json_value(
        TypeAdapter(StartProposal | StartFirstDesign | StartDialogue),
        row.command_json,
        failure=failure,
    )
    if (
        view.proposal_id,
        view.message_id,
        view.task_id,
        view.chat_id,
        view.parent_proposal_id,
        view.status,
    ) != (row.id, row.id, row.task_id, row.chat_id, row.parent_id, row.state):
        raise failure
    if (
        view.parent_proposal_id,
        view.request_text,
        view.base_version,
        view.base_digest,
        view.design_scope,
    ) != (
        command.parent_proposal_id,
        command.request_text,
        command.expected_version,
        command.expected_digest,
        command.design_scope,
    ) or not _matches_basis(view, command):
        raise failure
    return ProposalRecord(
        ProposalState.from_view(view),
        command,
        row.base_json,
        row.pins_json,
        row.context_json,
        row.profile_json,
        row.deadline,
        row.candidate_json,
        row.response_json,
        row.applicability_json,
    )


def _matches_basis(
    view: ProposalView, command: StartProposal | StartFirstDesign | StartDialogue
) -> bool:
    if view.discussion is not None and (
        not isinstance(command, StartProposal)
        or view.discussion.refinement.task_id != view.task_id
        or view.discussion.refinement.chat_id != view.chat_id
    ):
        return False
    if isinstance(command, StartDialogue):
        return (
            isinstance(view.requirement, FirstDesignBasis)
            and view.requirement.digest == command.analysis_digest
            and view.view_id == command.view_id
            and (view.data_subject_id, view.interaction_subject_id)
            == (
                (command.subject_id, None)
                if command.projection == "data"
                else (None, command.subject_id)
            )
        )
    if isinstance(command, StartFirstDesign):
        return (
            isinstance(view.requirement, FirstDesignBasis)
            and view.requirement.digest == command.analysis_digest
        )
    return not isinstance(view.requirement, FirstDesignBasis) and (
        view.requirement.id,
        view.requirement.revision,
        view.view_id,
        view.data_subject_id,
        view.interaction_subject_id,
        view.source_sketch_id,
        view.discussion.selection if view.discussion else None,
    ) == (
        command.requirement_id,
        command.requirement_revision,
        command.view_id,
        command.data_subject_id,
        command.interaction_subject_id,
        command.source_sketch_id,
        command.discussion,
    )


def write_view(
    row: ProposalRow, view: ProposalView, *, transition: ProposalTransition | None = None
) -> None:
    if (row.id, row.task_id, row.chat_id, row.parent_id) != (
        view.proposal_id,
        view.task_id,
        view.chat_id,
        view.parent_proposal_id,
    ):
        raise StoredDataCorrupt("proposal_snapshot_corrupt")
    try:
        proposal_record(row).state.validate_successor(
            ProposalState.from_view(view), transition=transition
        )
    except ValueError:
        raise StoredDataCorrupt("proposal_transition_corrupt") from None
    row.view_json = view.model_dump_json()
    row.state = view.status


def terminate_attempt(row: ProposalRow, termination: ProposalTermination) -> None:
    if row.state != termination.expected_status:
        return
    view: ProposalView = proposal_record(row).view
    write_view(row, view.with_status(termination.status, diagnostics=(termination.diagnostic,)))
