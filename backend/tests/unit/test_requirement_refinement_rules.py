from datetime import UTC, datetime
from typing import Final
from uuid import uuid4

import pytest
from pydantic import ValidationError

from solution_architect_ai.application.errors.chat_errors import Conflict, DiscussionStateConflict
from solution_architect_ai.application.internal.models.answer_review_models import (
    MessageEvidence,
    ReviewIntent,
)
from solution_architect_ai.application.internal.models.requirement_refinement_models import (
    RefinementCandidate,
)
from solution_architect_ai.application.internal.validation.requirement_refinement_validation import (
    validate_refinement_support,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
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
from solution_architect_ai.domain.messages import MessageRole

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


@pytest.mark.parametrize(
    "reference_kind", ["missing", "assistant", "invented_quote", "earlier_user", "foreign_message"]
)
def test_refinement_support_requires_exact_latest_user_evidence(reference_kind: str) -> None:
    latest: MessageView = MessageView(
        id=uuid4(),
        role=MessageRole.USER,
        content="Narrow only the pilot scope; preserve the remaining original rule.",
        position=3,
        incomplete=False,
    )
    earlier: MessageView = MessageView(
        id=uuid4(),
        role=MessageRole.USER,
        content="The initial suggestion.",
        position=1,
        incomplete=False,
    )
    assistant: MessageView = MessageView(
        id=uuid4(),
        role=MessageRole.ASSISTANT,
        content="An assistant suggestion.",
        position=2,
        incomplete=False,
    )
    references: dict[str, list[MessageEvidence]] = {
        "missing": [],
        "assistant": [MessageEvidence(message_id=assistant.id, quote=assistant.content)],
        "invented_quote": [MessageEvidence(message_id=latest.id, quote="A different rule")],
        "earlier_user": [MessageEvidence(message_id=earlier.id, quote=earlier.content)],
        "foreign_message": [MessageEvidence(message_id=uuid4(), quote=latest.content)],
    }
    candidate: RefinementCandidate = RefinementCandidate(
        intent="substantive", content=CONTENT, references=references[reference_kind]
    )
    with pytest.raises(DiscussionStateConflict, match="refinement_support_missing"):
        validate_refinement_support(candidate, [earlier, assistant, latest])


@pytest.mark.parametrize("intent", ["ambiguous_agreement", "hypothesis", "clarification"])
def test_uncertain_intent_does_not_become_a_proposal(intent: ReviewIntent) -> None:
    message: MessageView = MessageView(
        id=uuid4(),
        role=MessageRole.USER,
        content="Could this alternative apply?",
        position=1,
        incomplete=False,
    )
    candidate: RefinementCandidate = RefinementCandidate(
        intent=intent,
        content=CONTENT,
        references=[MessageEvidence(message_id=message.id, quote=message.content)],
    )
    with pytest.raises(DiscussionStateConflict, match="refinement_support_missing"):
        validate_refinement_support(candidate, [message])


def test_partial_scope_with_real_user_provenance_remains_exact() -> None:
    message: MessageView = MessageView(
        id=uuid4(),
        role=MessageRole.USER,
        content="Apply this only to the pilot; the rest is undecided.",
        position=1,
        incomplete=False,
    )
    candidate: RefinementCandidate = RefinementCandidate(
        intent="partial_agreement",
        content=CONTENT,
        references=[MessageEvidence(message_id=message.id, quote=message.content)],
    )
    assert validate_refinement_support(candidate, [message]) == CONTENT
