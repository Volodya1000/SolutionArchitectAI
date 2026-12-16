from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    AcceptRefinement,
    PrepareRefinement,
    RefinementBasis,
    RefinementContent,
    RefinementEvent,
    RefinementReview,
    RejectRefinement,
)
from solution_architect_ai.application.services.requirement_refinement_service import (
    check_refinement,
)

CONTENT: Final[RefinementContent] = RefinementContent(
    text="Pilot rule",
    reason="Capacity",
    scope="Pilot only",
    conditions="Unchanged schedule",
    divergence="A different retention period",
    open_remainder="Backups undecided",
)


def review(*, current: bool = True, sources_current: bool = True) -> RefinementReview:
    basis: RefinementBasis = RefinementBasis(
        analysis=ClarificationView(run_id=uuid4(), history_id=uuid4()),
        requirement_id=uuid4(),
        sources=[],
        previous_id=None,
        previous_text="Original rule",
        sources_current=sources_current,
    )
    proposal: RefinementEvent = RefinementEvent(
        operation_id=uuid4(),
        author_id=uuid4(),
        author="Server actor",
        created_at=datetime.now(UTC),
        version=1,
        proposal_id=uuid4(),
        status="proposed",
        basis=basis,
        message_ids=(uuid4(),),
        content=CONTENT,
    )
    return RefinementReview(
        version=1,
        current=current,
        basis=basis,
        events=[proposal],
        last_message_id=proposal.message_ids[-1],
    )


@pytest.mark.parametrize(("current", "sources_current"), [(False, True), (True, False)])
def test_accept_requires_current_conversation_and_sources(
    current: bool, sources_current: bool
) -> None:
    state: RefinementReview = review(current=current, sources_current=sources_current)
    with pytest.raises(Conflict, match="refinement_basis_changed"):
        check_refinement(
            state,
            AcceptRefinement(
                action="accept",
                operation_id=uuid4(),
                expected_version=1,
                proposal_id=state.events[-1].proposal_id,
            ),
        )


def test_rejection_can_preserve_reason_after_basis_changes() -> None:
    state: RefinementReview = review(current=False, sources_current=False)
    check_refinement(
        state,
        RejectRefinement(
            action="reject",
            operation_id=uuid4(),
            expected_version=1,
            proposal_id=state.events[-1].proposal_id,
            reason="Outdated basis",
        ),
    )


@pytest.mark.parametrize("wrong_version", [0, 2])
def test_two_tabs_must_confirm_exact_review_version(wrong_version: int) -> None:
    state: RefinementReview = review()
    with pytest.raises(Conflict, match="refinement_review_changed"):
        check_refinement(
            state,
            AcceptRefinement(
                action="accept",
                operation_id=uuid4(),
                expected_version=wrong_version,
                proposal_id=state.events[-1].proposal_id,
            ),
        )


def test_prepare_requires_completed_last_message() -> None:
    state: RefinementReview = review()
    with pytest.raises(Conflict, match="discussion_changed"):
        check_refinement(
            state,
            PrepareRefinement(
                action="prepare", operation_id=uuid4(), expected_version=1, last_message_id=uuid4()
            ),
        )


def test_content_requires_explicit_conditions_scope_and_open_remainder() -> None:
    with pytest.raises(ValidationError, match="open_remainder"):
        RefinementContent(**{**CONTENT.model_dump(), "open_remainder": "   "})
