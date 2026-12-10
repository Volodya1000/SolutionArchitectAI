"""Publication validates the selected accepted decision, independently of later edits."""

from dataclasses import replace
from typing import Final
from uuid import uuid4

import httpx
import pytest

from backend.test_helpers.applicability_http import (
    ApplicabilityHttpCase,
    accept_review,
    applicability_api_fixture,
    confirm_scope,
    mixed_proposal_fixture,
    prepared_proposal_fixture,
)
from solution_architect_ai.application.models.inbound.applicability_models import ApplicabilityView
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.proposal_models import ProposalView
from solution_architect_ai.application.models.inbound.publication_models import (
    DraftPublicationReview,
    PublicationResult,
    PublishDraft,
    SelectedDraftPublication,
)
from solution_architect_ai.application.models.outbound.git_models import Revision

__all__: Final[tuple[str, ...]] = (
    "applicability_api_fixture",
    "mixed_proposal_fixture",
    "prepared_proposal_fixture",
)
pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_historical_accepted_applicability_is_checked_without_substituting_newer_invalid_edit(
    proposal_api: ApplicabilityHttpCase,
    mixed_proposal: tuple[ProposalView, ApplicabilityView, DocumentVersionView],
) -> None:
    pending, scope, _ = mixed_proposal
    ready: ProposalView = await confirm_scope(proposal_api, pending, scope)
    await accept_review(proposal_api, ready)
    first: DraftView = await proposal_api.resources.drafts.get()
    assert first.model is not None
    second: DraftView = await proposal_api.resources.save_model(
        replace(
            first.model,
            checks=tuple(
                replace(check, details="Changed unaccepted applicability judgment")
                if check.validator_id == "architect-applicability/v1"
                else check
                for check in first.model.checks
            ),
        ),
        first.version,
    )
    assert second.validation.valid
    current_rejected: httpx.Response = await proposal_api.client.post(
        f"{proposal_api.root}/architecture/publications",
        json=PublishDraft(
            operation_id=uuid4(),
            draft_version=second.version,
            expected_head=pending.observed_head,
            reason="Missing durable applicability audit",
        ).model_dump(mode="json"),
    )
    assert current_rejected.status_code == 409, current_rejected.text
    assert current_rejected.json()["code"] == "applicability_review_stale"
    review: DraftPublicationReview = await proposal_api.resources.service.review(
        first.task_id, first.version, pending.observed_head
    )
    command: PublishDraft = PublishDraft(
        operation_id=uuid4(),
        draft_version=first.version,
        expected_head=pending.observed_head,
        reason="Publish the accepted historical audit",
        selection=SelectedDraftPublication(
            expected_current_version=second.version,
            selected_draft_digest=review.draft_digest,
            reviewed_diff_digest=review.reviewed_diff_digest,
        ),
    )
    result: PublicationResult = await proposal_api.resources.publish(command)
    revision: Revision = await proposal_api.resources.repository.read_revision(
        proposal_api.resources.scope, result.commit_sha
    )
    assert result.draft_version == first.version
    assert revision.model.decisions == first.model.decisions
    assert tuple(
        check
        for check in revision.model.checks
        if check.validator_id == "architect-applicability/v1"
    ) == tuple(
        check for check in first.model.checks if check.validator_id == "architect-applicability/v1"
    )
    assert await proposal_api.resources.drafts.get() == second
