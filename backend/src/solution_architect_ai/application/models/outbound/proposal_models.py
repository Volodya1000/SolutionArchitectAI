from dataclasses import dataclass, replace
from datetime import datetime
from typing import Annotated, ClassVar

from pydantic import BeforeValidator, ConfigDict, Field, PlainSerializer

from solution_architect_ai.application.internal.models.proposal_state import ProposalState
from solution_architect_ai.application.models.inbound.first_design import (
    StartDialogue,
    StartFirstDesign,
)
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


def _read_state(value: object) -> ProposalState:
    return (
        value
        if isinstance(value, ProposalState)
        else ProposalState.from_view(ProposalView.model_validate(value))
    )


def _write_state(value: ProposalState) -> ProposalView:
    return value.to_view()


@dataclass(frozen=True)
class ProposalRecord:
    __pydantic_config__: ClassVar[ConfigDict] = ConfigDict(serialize_by_alias=True)
    state: Annotated[
        ProposalState,
        BeforeValidator(_read_state),
        PlainSerializer(_write_state, return_type=ProposalView),
        Field(alias="view"),
    ]
    command: StartProposal | StartFirstDesign | StartDialogue
    base_json: str
    pins_json: str
    context_json: str
    profile_json: str
    deadline: datetime
    candidate_json: str | None = None
    response_json: str | None = None
    applicability_json: str | None = None

    @property
    def view(self) -> ProposalView:
        return self.state.to_view()

    @property
    def scoped_command(self) -> StartProposal:
        if not isinstance(self.command, StartProposal):
            raise ValueError("Expected a scoped proposal")
        return self.command

    def with_view(self, view: ProposalView) -> "ProposalRecord":
        return replace(self, state=ProposalState.from_view(view))
