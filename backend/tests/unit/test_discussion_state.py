import pytest

from solution_architect_ai.domain.discussions import (
    DiscussionConflict,
    DiscussionState,
    discussion_revision,
    require_open_discussion,
)


@pytest.mark.parametrize(
    ("current", "target", "revision"),
    [
        (DiscussionState.OPEN, DiscussionState.CLOSED, 4),
        (DiscussionState.CLOSED, DiscussionState.OPEN, 4),
        (DiscussionState.OPEN, DiscussionState.OPEN, 3),
        (DiscussionState.CLOSED, DiscussionState.CLOSED, 3),
    ],
)
def test_state_changes_advance_revision_and_repeated_state_is_a_noop(
    current: DiscussionState, target: DiscussionState, revision: int
) -> None:
    assert discussion_revision(current, target, 3, 3, active=False) == revision


def test_stale_revision_cannot_finish_a_resumed_topic() -> None:
    with pytest.raises(DiscussionConflict, match="discussion_revision_changed"):
        discussion_revision(DiscussionState.OPEN, DiscussionState.CLOSED, 2, 0, active=False)


def test_active_generation_must_end_before_finishing() -> None:
    with pytest.raises(DiscussionConflict, match="discussion_run_active"):
        discussion_revision(DiscussionState.OPEN, DiscussionState.CLOSED, 0, 0, active=True)


def test_closed_topic_requires_explicit_resume_before_new_messages() -> None:
    with pytest.raises(DiscussionConflict, match="discussion_closed"):
        require_open_discussion(DiscussionState.CLOSED)
    require_open_discussion(DiscussionState.OPEN)
