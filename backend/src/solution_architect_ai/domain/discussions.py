from enum import StrEnum


class DiscussionState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class DiscussionConflict(Exception):
    def __init__(self, reason: str) -> None:
        self.reason: str = reason
        super().__init__(reason)


def discussion_revision(
    current: DiscussionState,
    target: DiscussionState,
    revision: int,
    expected_revision: int,
    *,
    active: bool,
) -> int:
    if revision != expected_revision:
        raise DiscussionConflict("discussion_revision_changed")
    if target == DiscussionState.CLOSED and active:
        raise DiscussionConflict("discussion_run_active")
    return revision + int(current != target)


def require_open_discussion(state: DiscussionState) -> None:
    if state != DiscussionState.OPEN:
        raise DiscussionConflict("discussion_closed")
