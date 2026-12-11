"""Snapshot admission errors and legacy command identities need no database."""

from typing import Final
from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.publication.publication_review import (
    publication_command_json,
    verify_publication_review,
)
from solution_architect_ai.application.models.inbound.git_models import ModelDiff
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    PublishDraft,
    SelectedDraftPublication,
)

HEAD: Final[str] = "a" * 40
DRAFT_DIGEST: Final[str] = "b" * 64
REVIEW_DIGEST: Final[str] = "c" * 64


@pytest.mark.parametrize(
    ("field", "value", "code"),
    [
        ("expected_current_version", 3, "draft_version_conflict"),
        ("selected_draft_digest", "d" * 64, "draft_digest_mismatch"),
        ("reviewed_diff_digest", "e" * 64, "publication_review_conflict"),
    ],
)
def test_selected_command_requires_exact_reviewed_snapshot_and_task_state(
    field: str, value: int | str, code: str
) -> None:
    review: DraftPublicationReview = DraftPublicationReview(
        task_id=uuid4(),
        draft_version=1,
        draft_base=HEAD,
        draft_digest=DRAFT_DIGEST,
        current_draft_version=2,
        current_draft_base=HEAD,
        current_draft_digest="f" * 64,
        expected_head=HEAD,
        head_model_digest="0" * 64,
        diff=ModelDiff(HEAD, DRAFT_DIGEST, (), ()),
        requires_base_review=True,
        reviewed_diff_digest=REVIEW_DIGEST,
    )
    selection: SelectedDraftPublication = SelectedDraftPublication.model_validate(
        {
            "expected_current_version": 2,
            "selected_draft_digest": DRAFT_DIGEST,
            "reviewed_diff_digest": REVIEW_DIGEST,
        }
        | {field: value}
    )
    command: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=1,
        expected_head=HEAD,
        reason="Explicit selection",
        selection=selection,
    )
    with pytest.raises(ArchitectureFailure) as caught:
        verify_publication_review(command, review)
    assert caught.value.code == code


def test_current_publication_preserves_pre_selection_journal_request_bytes() -> None:
    command: PublishDraft = PublishDraft(
        operation_id=UUID("00000000-0000-4000-8000-000000000001"),
        draft_version=7,
        expected_head=HEAD,
        reason="Original current publication",
    )
    assert publication_command_json(command) == (
        '{"operation_id":"00000000-0000-4000-8000-000000000001","draft_version":7,'
        '"expected_head":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",'
        '"reason":"Original current publication"}'
    )
