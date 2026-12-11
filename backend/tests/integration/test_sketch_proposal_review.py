from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Final
from uuid import UUID, uuid4

import httpx
import pytest

from backend.test_helpers.acceptance_case import AcceptanceCase, acceptance_resources
from backend.test_helpers.proposal_acceptance import (
    add_unrelated_obligation,
    sketch_reviewed_record,
)
from backend.test_helpers.proposals import proposal_stores
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
    ApplicabilityView,
    ConfirmApplicability,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalCommand,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.inbound.sketch_models import SketchCommand, SketchView
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from solution_architect_ai.persistence.sketches import SqlAlchemySketchStore
from solution_architect_ai.persistence.store_context import SqlAlchemyStoreContext

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def prepare_sketch_review(
    case: AcceptanceCase, *, ambiguous: bool, revised: bool
) -> ProposalRecord:
    record: ProposalRecord = case.record
    base: VerifiedProposalBase = case.preflight.base
    if ambiguous:
        record, base = add_unrelated_obligation(record, base)
        await case.resources.save_model(base.model, base.pins.version - 1)
        case.preflight.base = base
    sketch: SketchView
    record, sketch = sketch_reviewed_record(record, base, revised=revised)
    sketches: SqlAlchemyStoreContext[SqlAlchemySketchStore] = SqlAlchemyStoreContext(
        case.resources.sessions,
        partial(SqlAlchemySketchStore, task_id=record.view.task_id),
    )
    async with sketches.open() as sketch_store:
        await sketch_store.save(
            SketchCommand(
                operation_id=uuid4(),
                source=sketch.source,
                kind=sketch.kind,
                instruction=sketch.instruction,
            ),
            sketch,
            b"<svg/>",
        )
    store: SqlAlchemyProposalStore
    async with proposal_stores(case.resources.sessions).open() as store:
        await store.claim(
            replace(record, view=record.view.with_status(ProposalStatus.RUNNING)), "3" * 64
        )
        assert await store.finish(record)
    return record


def controlled_source_boundary(case: AcceptanceCase, monkeypatch: pytest.MonkeyPatch) -> None:
    async def load(
        _preflight: ProposalPreflight,
        expected_version: int | None = None,
        expected_digest: str | None = None,
        requirement_ref: EntityRevision | None = None,
        view_id: UUID | None = None,
    ) -> VerifiedProposalBase:
        return await case.preflight.load(
            expected_version, expected_digest, requirement_ref, view_id
        )

    async def verify(_preflight: ProposalPreflight, model: ArchitectureModel) -> None:
        # This fixture isolates frozen-context reconstruction from source byte/parse verification.
        await case.preflight.verify(model)

    monkeypatch.setattr(ProposalPreflight, "load", load)
    monkeypatch.setattr(ProposalPreflight, "verify", verify)


async def read_ready_review(
    case: AcceptanceCase,
    client: httpx.AsyncClient,
    record: ProposalRecord,
    *,
    ambiguous: bool,
) -> ProposalView:
    root: str = f"/api/tasks/{record.view.task_id}/proposals/{record.view.proposal_id}"
    response: httpx.Response = await client.get(root)
    assert response.status_code == 200, response.text
    assert response.json()["source_sketch_id"] == str(record.command.source_sketch_id)
    if ambiguous:
        assert response.json()["status"] == "needs_input"
        assert response.json()["actions"] == ["revise"]
        assert response.json()["applicability_review_available"] is True
        response = await client.get(root + "/applicability")
        assert response.status_code == 200, response.text
        review: ApplicabilityView = ApplicabilityView.model_validate_json(response.content)
        assert len(review.rows) == 1
        response = await client.post(
            root + "/applicability",
            json=ConfirmApplicability(
                operation_id=uuid4(),
                expected_version=review.base_version,
                snapshot_digest=review.snapshot_digest,
                expected_review_digest=review.review_digest,
                confirm_catalogue=True,
                choices=(
                    ApplicabilityChoice(
                        kind=review.rows[0].kind,
                        id=review.rows[0].id,
                        revision=review.rows[0].revision,
                        applicability=Applicability.NOT_APPLICABLE,
                        reason="Daily loading does not change payroll retention.",
                    ),
                ),
            ).model_dump(mode="json"),
        )
        assert response.status_code == 200, response.text
    ready: ProposalView = ProposalView.model_validate_json(response.content)
    assert ready.status == ProposalStatus.READY
    assert ready.actions == ("reject", "revise", "accept")
    assert ready.source_sketch_id == record.command.source_sketch_id
    assert ready.input_digest == record.view.input_digest
    refreshed: httpx.Response = await client.get(root)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json() == ready.model_dump(mode="json")
    assert (await case.resources.drafts.get()).version == record.view.base_version
    return ready


async def accept_exact_review(
    case: AcceptanceCase,
    client: httpx.AsyncClient,
    record: ProposalRecord,
    ready: ProposalView,
) -> None:
    store: SqlAlchemyProposalStore
    async with proposal_stores(case.resources.sessions).open() as store:
        before: ProposalRecord = await store.get(record.view.proposal_id)
    response: httpx.Response = await client.post(
        f"/api/tasks/{record.view.task_id}/proposals/{record.view.proposal_id}/accept",
        json=ProposalCommand(
            operation_id=uuid4(),
            expected_version=ready.base_version,
            expected_review_digest=ready.review_digest,
        ).model_dump(mode="json"),
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    assert response.json()["actions"] == []
    assert response.json()["source_sketch_id"] == str(record.command.source_sketch_id)
    assert response.json()["accepted_digest"] == ready.candidate_digest
    assert (await case.resources.drafts.get()).canonical_json == before.candidate_json
    async with proposal_stores(case.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(record.view.proposal_id)
    assert saved.context_json == record.context_json
    assert saved.view.input_digest == record.view.input_digest
    assert saved.view.diff == ready.diff
    assert (
        await case.resources.repository.read_head(
            case.resources.scope, case.resources.binding.branch_ref or ""
        )
        == record.view.observed_head
    )


@pytest.mark.parametrize("ambiguous", [False, True])
@pytest.mark.parametrize("revised", [False, True])
async def test_sketch_backed_proposal_remains_reviewable_through_acceptance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    ambiguous: bool,
    revised: bool,
) -> None:
    async with acceptance_resources(tmp_path, monkeypatch) as case:
        record: ProposalRecord = await prepare_sketch_review(
            case, ambiguous=ambiguous, revised=revised
        )
        controlled_source_boundary(case, monkeypatch)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=case.resources.app), base_url="http://test"
        ) as client:
            ready: ProposalView = await read_ready_review(case, client, record, ambiguous=ambiguous)
            await accept_exact_review(case, client, record, ready)
