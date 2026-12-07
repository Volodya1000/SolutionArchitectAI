"""Real SQL/Git transaction tests; source validation has a controlled boundary here."""

import asyncio
from collections.abc import AsyncGenerator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

# Git adapter return type; this test does not execute arbitrary subprocess commands.
from subprocess import CompletedProcess  # nosec B404
from typing import Final
from unittest.mock import AsyncMock
from uuid import UUID, uuid4
from zipfile import ZipFile

import httpx
import pytest
from alembic import command as migration_command
from alembic.config import Config
from sqlalchemy import func, select, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncSession

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.proposal_acceptance import acceptance_record
from backend.test_helpers.proposals import proposal_stores
from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.applicability_review import (
    ambiguous_obligations,
    applicability_snapshot,
    checked_review,
)
from solution_architect_ai.application.internal.architecture.design_context import build_context
from solution_architect_ai.application.internal.architecture.design_preview import (
    REVIEW_ADAPTER as CORE_REVIEW_ADAPTER,
)
from solution_architect_ai.application.internal.architecture.design_preview import (
    DesignReviewPayload,
    describe_candidate,
)
from solution_architect_ai.application.internal.architecture.design_serialization import (
    canonical_payload,
    digest_text,
)
from solution_architect_ai.application.internal.architecture.proposal_acceptance import (
    ProposalAcceptance,
)
from solution_architect_ai.application.internal.architecture.proposal_lifecycle import (
    require_transition,
)
from solution_architect_ai.application.internal.architecture.proposal_mapping import preview_view
from solution_architect_ai.application.internal.architecture.proposal_preflight import (
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.architecture.publication_runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    REVIEW,
    ApplicabilityAudit,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignDelta,
    DesignPreview,
)
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
)
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalCommand,
    ProposalStatus,
    ProposalView,
)
from solution_architect_ai.application.models.outbound.architecture_models import DecodedModel
from solution_architect_ai.application.models.outbound.git_models import (
    CommitMetadata,
    FrozenCommit,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalStore
from solution_architect_ai.application.services.task_service import TaskAccess
from solution_architect_ai.di.architecture import TaskContextResolver
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.persistence.architecture.models import ArchitectureRevisionRow
from solution_architect_ai.persistence.models import ChatRow, TaskRow
from solution_architect_ai.persistence.proposals.models import ProposalCommandRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore
from tools.design_evaluation.replay_reviews import PINS, RECORD

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


class ControlledPreflight(ProposalPreflight):
    """No byte/parse claims: these tests isolate the acceptance SQL/Git boundary."""

    def __init__(
        self,
        task: ArchitectureTaskContext,
        codec: ArchitectureCodec,
        publication: PublicationRuntime,
        base: VerifiedProposalBase,
    ) -> None:
        super().__init__(task, codec, publication.repository, publication.sources)
        self.base: VerifiedProposalBase = base
        self.verified: int = 0
        self.source_error: bool = False
        self.unavailable_model_name: str | None = None

    async def verify(self, _model: ArchitectureModel) -> None:
        self.verified += 1
        if self.source_error or _model.name == self.unavailable_model_name:
            raise ArchitectureFailure("proposal_source_unavailable", "Source access revoked")

    async def load(
        self,
        expected_version: int | None = None,
        expected_digest: str | None = None,
        requirement_ref: EntityRevision | None = None,
        view_id: UUID | None = None,
    ) -> VerifiedProposalBase:
        assert expected_version == self.base.pins.version
        assert expected_digest == self.base.pins.digest
        assert requirement_ref == self.base.pins.requirement_refs[0]
        assert view_id == self.base.model.views[0].id
        return self.base


@dataclass
class AcceptanceCase:
    resources: PublicationResources
    record: ProposalRecord
    preflight: ControlledPreflight
    acceptance: ProposalAcceptance

    def command(self) -> ProposalCommand:
        return ProposalCommand(
            operation_id=uuid4(),
            expected_version=1,
            expected_review_digest=self.record.view.review_digest,
        )

    async def accept(self, command: ProposalCommand) -> ProposalView:
        return await self.acceptance.accept(self.record.view.proposal_id, command)

    async def assert_durable(self, version: int, status: str) -> None:
        session: AsyncSession
        async with self.resources.sessions() as session:
            assert (
                await session.scalar(select(func.count()).select_from(ArchitectureRevisionRow))
                == version
            )
        store: SqlAlchemyProposalStore
        async with proposal_stores(self.resources.sessions).open() as store:
            assert (await store.get(self.record.view.proposal_id)).view.status == status


@pytest.fixture(name="acceptance_case")
async def acceptance_case_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncGenerator[AcceptanceCase]:
    async with publication_resources(tmp_path, monkeypatch) as resources:
        chat_id: UUID = uuid4()
        session: AsyncSession
        async with resources.sessions() as session, session.begin():
            session.add(
                ChatRow(id=chat_id, task_id=resources.binding.task_id, title="Accept exact diff")
            )
        record: ProposalRecord
        base: VerifiedProposalBase
        record, base = acceptance_record(
            resources.scope.workspace_id,
            resources.binding.task_id,
            chat_id,
            resources.binding.head_sha or "",
        )
        await resources.save_model(base.model, 0)
        store: SqlAlchemyProposalStore
        async with proposal_stores(resources.sessions).open() as store:
            await store.claim(
                replace(
                    record, view=record.view.model_copy(update={"status": ProposalStatus.RUNNING})
                ),
                "1" * 64,
            )
            assert await store.finish(record)
        resolver: TaskContextResolver = await resources.app.state.dishka_container.get(
            TaskContextResolver
        )
        task: ArchitectureTaskContext = await resolver.resolve(
            resources.binding.task_id, TaskAccess.READ
        )
        publication: PublicationRuntime = await resources.app.state.dishka_container.get(
            PublicationRuntime
        )
        codec: ArchitectureCodec = await resources.app.state.dishka_container.get(ArchitectureCodec)
        preflight: ControlledPreflight = ControlledPreflight(task, codec, publication, base)
        yield AcceptanceCase(
            resources,
            record,
            preflight,
            ProposalAcceptance(
                proposal_stores(resources.sessions), preflight, task, codec, publication
            ),
        )


async def external_commit(case: AcceptanceCase) -> FrozenCommit:
    head: str = case.record.view.observed_head
    frozen: FrozenCommit = case.resources.repository.plan_commit(
        case.resources.scope,
        replace(case.preflight.base.model, name="External event after acceptance"),
        CommitMetadata(
            uuid4(),
            case.record.view.task_id,
            1,
            head,
            "a" * 64,
            case.resources.drafts.actor.id,
            "External writer",
            "External event",
            1,
            "+0000",
        ),
    )
    await case.resources.repository.write_objects(case.resources.scope, frozen)
    return frozen


def archived_review_for_route(
    case: AcceptanceCase, repetition: int
) -> tuple[ProposalRecord, VerifiedProposalBase]:
    """Rehost a baseline review envelope; protected source access is controlled below."""
    path: Path = Path(__file__).resolve().parents[3] / (
        "docs/technical/evidence/design-readiness-2026-12-03/baseline-reviews.zip"
    )
    with ZipFile(path) as archive:
        record: ProposalRecord = RECORD.validate_json(archive.read(f"DR-06-{repetition}.json"))
    codec: ArchitectureCodec = case.acceptance.codec
    base: DecodedModel = codec.decode(record.base_json)
    candidate: DecodedModel = codec.decode(record.candidate_json or "")
    assert base.model is not None
    assert candidate.model is not None
    context: DesignContext = build_context(
        base.model,
        EntityRevision(record.command.requirement_id, record.command.requirement_revision),
        record.command.view_id,
        record.command.request_text,
    )
    old_preview: DesignPreview = describe_candidate(
        context,
        candidate.model,
        record.view.proposal_id,
        codec,
        (),
    )
    # Codec round trips sort nested visuals. Preserve the actual baseline's exact diff order.
    diff: tuple[DesignDelta, ...] = tuple(
        DesignDelta(delta.path, delta.before, delta.after) for delta in record.view.diff
    )
    old_preview = replace(
        old_preview,
        diff=diff,
        review_digest=digest_text(
            canonical_payload(
                DesignReviewPayload(
                    "design-review-core-1",
                    record.view.proposal_id,
                    context.model.workspace_id,
                    context.input_digest,
                    old_preview.candidate_digest or "",
                    diff,
                ),
                CORE_REVIEW_ADAPTER,
            )
        ),
    )
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    initial: ProposalView = record.view.model_copy(
        update={
            "task_id": case.record.view.task_id,
            "chat_id": case.record.view.chat_id,
        }
    )
    return replace(
        record,
        view=preview_view(initial, response, old_preview, record.pins_json, context),
        # Rehosting starts a current attempt rather than reusing the archived, expired lease.
        deadline=case.record.deadline,
    ), VerifiedProposalBase(base.model, PINS.validate_json(record.pins_json))


@pytest.mark.parametrize("repetition", [1, 2, 3])
@pytest.mark.parametrize("scope_reviewed", [False, True])
async def test_archived_ready_review_cannot_append_through_normal_accept_route(
    acceptance_case: AcceptanceCase,
    monkeypatch: pytest.MonkeyPatch,
    repetition: int,
    scope_reviewed: bool,
) -> None:
    case: AcceptanceCase = acceptance_case
    record: ProposalRecord
    base: VerifiedProposalBase
    record, base = archived_review_for_route(case, repetition)
    if scope_reviewed:
        record = with_architect_scope(record, base, case.resources.actor.id)
    store: SqlAlchemyProposalStore
    async with proposal_stores(case.resources.sessions).open() as store:
        await store.claim(
            replace(record, view=record.view.with_status(ProposalStatus.RUNNING)), "2" * 64
        )
        assert await store.finish(record)

    async def load(_preflight: ProposalPreflight, *_arguments: object) -> VerifiedProposalBase:
        return base

    async def verify(_preflight: ProposalPreflight, _model: ArchitectureModel) -> None:
        # The archived document UUIDs were never uploaded into this disposable database.
        return None

    monkeypatch.setattr(ProposalPreflight, "load", load)
    monkeypatch.setattr(ProposalPreflight, "verify", verify)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=case.resources.app), base_url="http://test"
    ) as client:
        card: httpx.Response = await client.get(
            f"/api/tasks/{case.record.view.task_id}/proposals/{record.view.proposal_id}"
        )
        assert card.status_code == 200, card.text
        assert card.json()["status"] == "needs_input"
        assert "accept" not in card.json()["actions"]
        response: httpx.Response = await client.post(
            f"/api/tasks/{case.record.view.task_id}/proposals/{record.view.proposal_id}/accept",
            json=ProposalCommand(
                operation_id=uuid4(),
                expected_version=record.view.base_version,
                expected_review_digest=record.view.review_digest,
            ).model_dump(mode="json"),
        )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "stale"
    assert response.json()["diagnostics"] == ["proposal_review_conflict"]
    session: AsyncSession
    async with case.resources.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ArchitectureRevisionRow)) == 1
    assert (
        await case.resources.repository.read_head(
            case.resources.scope, case.resources.binding.branch_ref or ""
        )
        == case.record.view.observed_head
    )


async def test_accept_commits_exact_candidate_and_replays_after_head_advances(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    command: ProposalCommand = case.command()
    accepted: ProposalView = await case.accept(command)
    assert accepted.status == "accepted"
    assert accepted.accepted_version == 2
    assert accepted.accepted_digest == case.record.view.candidate_digest
    assert accepted.decision_actor_id == case.resources.drafts.actor.id
    assert accepted.decided_at is not None
    assert (await case.resources.drafts.get()).canonical_json == case.record.candidate_json
    frozen: FrozenCommit = await external_commit(case)
    await case.resources.repository.commands.run(
        case.resources.scope.repository_id,
        (
            "update-ref",
            case.resources.binding.branch_ref or "",
            frozen.planned_sha,
            case.record.view.observed_head,
        ),
    )

    assert await case.accept(command) == accepted
    await case.assert_durable(2, "accepted")
    with pytest.raises(ArchitectureFailure, match="уже решено"):
        await case.accept(case.command())
    case.preflight.source_error = True
    with pytest.raises(ArchitectureFailure) as inaccessible:
        await case.accept(command)
    assert inaccessible.value.code == "proposal_source_unavailable"


async def test_receipt_failure_rolls_back_append_and_allows_same_operation_retry(
    acceptance_case: AcceptanceCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case: AcceptanceCase = acceptance_case
    command: ProposalCommand = case.command()
    original: Callable[
        [SqlAlchemyProposalStore, ProposalView, UUID, str, ProposalAction], Awaitable[None]
    ] = SqlAlchemyProposalStore.decision

    async def crash_after_receipt(
        store: SqlAlchemyProposalStore,
        view: ProposalView,
        operation_id: UUID,
        digest: str,
        action: ProposalAction,
    ) -> None:
        await original(store, view, operation_id, digest, action)
        raise RuntimeError("receipt crash")

    with monkeypatch.context() as patch:
        patch.setattr(SqlAlchemyProposalStore, "decision", crash_after_receipt)
        with pytest.raises(RuntimeError, match="receipt crash"):
            await case.accept(command)
    await case.assert_durable(1, "ready")
    session: AsyncSession
    async with case.resources.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ProposalCommandRow)) == 1
    assert (await case.accept(command)).accepted_version == 2
    await case.assert_durable(2, "accepted")


async def test_changed_only_actual_head_persists_stale_without_append(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    frozen: FrozenCommit = await external_commit(case)
    await case.resources.repository.commands.run(
        case.resources.scope.repository_id,
        (
            "update-ref",
            case.resources.binding.branch_ref or "",
            frozen.planned_sha,
            case.record.view.observed_head,
        ),
    )
    command: ProposalCommand = case.command()
    result: ProposalView = await case.accept(command)
    assert result.status == "stale"
    assert "git_head_conflict" in result.diagnostics
    assert result.diff == case.record.view.diff
    assert result.stale_base is not None
    assert result.stale_base.observed_head == frozen.planned_sha
    assert result.stale_base.diff == ()
    assert await case.accept(command) == result
    await case.assert_durable(1, "stale")


async def test_transient_ref_lock_keeps_ready_and_allows_the_same_accept_retry(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    command: ProposalCommand = case.command()
    async with case.resources.repository.hold_ref(
        case.resources.scope,
        case.resources.binding.branch_ref or "",
        case.record.view.observed_head,
    ):
        with pytest.raises(ArchitectureFailure) as caught:
            await case.accept(command)
        assert caught.value.code == "git_ref_busy"
        await case.assert_durable(1, "ready")
    assert (await case.accept(command)).accepted_version == 2
    await case.assert_durable(2, "accepted")


async def test_two_independent_accepts_append_once(acceptance_case: AcceptanceCase) -> None:
    case: AcceptanceCase = acceptance_case
    command: ProposalCommand = case.command()
    results: Sequence[ProposalView] = await asyncio.gather(
        case.accept(command), case.accept(command)
    )
    assert results[0] == results[1]
    await case.assert_durable(2, "accepted")
    session: AsyncSession
    async with case.resources.sessions() as session:
        assert await session.scalar(select(func.count()).select_from(ProposalCommandRow)) == 2


async def test_distinct_accept_commands_compete_for_one_version(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    results: Sequence[ProposalView | BaseException] = await asyncio.gather(
        case.accept(case.command()), case.accept(case.command()), return_exceptions=True
    )
    assert sum(isinstance(item, ProposalView) for item in results) == 1
    assert sum(isinstance(item, ArchitectureFailure) for item in results) == 1
    await case.assert_durable(2, "accepted")


async def test_operation_reuse_with_changed_payload_and_read_only_actor_is_blocked(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    command: ProposalCommand = case.command()
    await case.accept(command)
    with pytest.raises(ArchitectureFailure) as conflict:
        await case.accept(command.model_copy(update={"reason": "Changed payload"}))
    assert conflict.value.code == "proposal_operation_conflict"
    case.acceptance.actor = replace(case.acceptance.actor, can_write=False)
    with pytest.raises(PermissionDenied):
        await case.accept(command)
    await case.assert_durable(2, "accepted")


async def test_changed_draft_is_stale_and_does_not_append_the_original_diff(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    await case.resources.save_model(replace(case.preflight.base.model, name="Newer draft"), 1)
    stale: ProposalView = await case.accept(case.command())
    assert stale.status == "stale"
    assert stale.diff == case.record.view.diff
    assert stale.accepted_version is None
    assert "proposal_base_changed" in stale.diagnostics
    assert stale.stale_base is not None
    assert stale.stale_base.version == 2
    assert stale.stale_base.observed_head == case.record.view.observed_head
    assert [delta.path for delta in stale.stale_base.diff] == ["model.json"]
    assert "Newer draft" in (stale.stale_base.diff[0].after or "")
    await case.assert_durable(2, "stale")


async def test_stale_comparison_hides_current_content_when_current_source_is_inaccessible(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    name: str = "Unverified current source must not escape"
    await case.resources.save_model(replace(case.preflight.base.model, name=name), 1)
    case.preflight.unavailable_model_name = name
    stale: ProposalView = await case.accept(case.command())
    assert stale.status == "stale"
    assert stale.stale_base is not None
    assert stale.stale_base.version == 2
    assert len(stale.stale_base.digest) == 64
    assert stale.stale_base.diff == ()
    assert stale.stale_base.diagnostic == "proposal_comparison_source_unavailable"
    assert name not in stale.model_dump_json()
    assert stale.diff == case.record.view.diff
    await case.assert_durable(2, "stale")


async def test_stale_replay_and_get_reverify_sources_added_after_the_original_proposal(
    acceptance_case: AcceptanceCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case: AcceptanceCase = acceptance_case
    name: str = "Source visible only while authorized"
    await case.resources.save_model(replace(case.preflight.base.model, name=name), 1)
    command: ProposalCommand = case.command()
    first: ProposalView = await case.accept(command)
    assert first.stale_base is not None
    assert first.stale_base.diff
    case.preflight.unavailable_model_name = name

    replay: ProposalView = await case.accept(command)
    assert replay.stale_base is not None
    assert replay.stale_base.diff == ()
    assert name not in replay.model_dump_json()
    monkeypatch.setattr(ProposalPreflight, "verify", AsyncMock(side_effect=case.preflight.verify))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=case.resources.app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.get(
            f"/api/tasks/{case.record.view.task_id}/proposals/{case.record.view.proposal_id}"
        )
        assert response.status_code == 200
        assert response.json()["stale_base"]["diff"] == []
        assert name not in response.text
    store: SqlAlchemyProposalStore
    async with proposal_stores(case.resources.sessions).open() as store:
        saved: ProposalRecord = await store.get(case.record.view.proposal_id)
        assert saved.view.stale_base == first.stale_base


def migrate_decision_metadata(connection: Connection, *, upgrade: bool) -> None:
    config: Config = Config(str(Path(__file__).parents[2] / "alembic.ini"))
    config.attributes["connection"] = connection
    if upgrade:
        migration_command.upgrade(config, "head")
    else:
        migration_command.downgrade(config, "0016_architecture_proposals")


async def test_upgrade_keeps_6a_review_and_accepts_it_with_decision_audit(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    session: AsyncSession
    async with case.resources.sessions() as session, session.begin():
        await session.execute(
            text(
                "UPDATE architecture_proposals SET view_json = "
                "(view_json::jsonb - ARRAY['decision_actor_id', 'decision_actor_name', "
                "'decided_at', 'stale_base'])::text WHERE id = :id"
            ),
            {"id": case.record.view.proposal_id},
        )
        before: str = (
            await session.execute(
                text("SELECT view_json FROM architecture_proposals WHERE id = :id"),
                {"id": case.record.view.proposal_id},
            )
        ).scalar_one()
        connection: AsyncConnection = await session.connection()
        await connection.run_sync(migrate_decision_metadata, upgrade=False)
        await connection.run_sync(migrate_decision_metadata, upgrade=True)
        after: str = (
            await session.execute(
                text("SELECT view_json FROM architecture_proposals WHERE id = :id"),
                {"id": case.record.view.proposal_id},
            )
        ).scalar_one()
        assert after == before

    accepted: ProposalView = await case.accept(case.command())
    assert accepted.accepted_version == 2
    assert accepted.decision_actor_name == case.resources.drafts.actor.name
    await case.assert_durable(2, "accepted")


async def test_independent_git_writer_is_blocked_through_sql_commit(
    acceptance_case: AcceptanceCase,
) -> None:
    case: AcceptanceCase = acceptance_case
    frozen: FrozenCommit = await external_commit(case)
    attempted: list[str] = []

    async def write_head(phase: str) -> None:
        result: CompletedProcess[bytes] = await case.resources.repository.commands.run(
            case.resources.scope.repository_id,
            (
                "-c",
                "core.filesRefLockTimeout=0",
                "update-ref",
                case.resources.binding.branch_ref or "",
                frozen.planned_sha,
                case.record.view.observed_head,
            ),
            check=False,
        )
        assert result.returncode != 0
        assert b"cannot lock ref" in result.stderr
        attempted.append(phase)

    class CommitProbe:
        @asynccontextmanager
        async def open(self) -> AsyncGenerator[ProposalStore]:
            store: SqlAlchemyProposalStore
            probe: bool = False
            async with proposal_stores(case.resources.sessions).open() as store:
                yield store
                probe = (await store.get(case.record.view.proposal_id)).view.status == "accepted"
                if probe:
                    await write_head("before SQL commit")
            if probe:
                await write_head("after SQL commit")

    case.acceptance.context = CommitProbe()
    assert (await case.accept(case.command())).accepted_version == 2
    assert attempted == ["before SQL commit", "after SQL commit"]
    await case.resources.repository.commands.run(
        case.resources.scope.repository_id,
        (
            "update-ref",
            case.resources.binding.branch_ref or "",
            frozen.planned_sha,
            case.record.view.observed_head,
        ),
    )
    await case.assert_durable(2, "accepted")


async def test_assembled_accept_route_returns_a_durable_exact_receipt(
    acceptance_case: AcceptanceCase,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    case: AcceptanceCase = acceptance_case
    monkeypatch.setattr(ProposalPreflight, "verify", AsyncMock())
    monkeypatch.setattr(ProposalPreflight, "load", AsyncMock(return_value=case.preflight.base))
    command: ProposalCommand = case.command()
    url: str = f"/api/tasks/{case.record.view.task_id}/proposals/{case.record.view.proposal_id}"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=case.resources.app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.post(
            f"{url}/accept", json=command.model_dump(mode="json")
        )
        assert response.status_code == 200, response.text
        assert response.json()["accepted_digest"] == case.record.view.candidate_digest
        replay: httpx.Response = await client.post(
            f"{url}/accept", json=command.model_dump(mode="json")
        )
        assert replay.json() == response.json()
        restored: httpx.Response = await client.get(url)
        assert restored.json() == response.json()
        session: AsyncSession
        async with case.resources.sessions() as session, session.begin():
            task: TaskRow | None = await session.get(TaskRow, case.record.view.task_id)
            assert task is not None
            task.git_state = "reconciliation_required"
        reconciled_replay: httpx.Response = await client.post(
            f"{url}/accept", json=command.model_dump(mode="json")
        )
        assert reconciled_replay.status_code == 200, reconciled_replay.text
        assert reconciled_replay.json() == response.json()
    await case.assert_durable(2, "accepted")


@pytest.mark.parametrize("action", ["reject", "revise"])
async def test_accept_races_competing_decision_with_one_winner(
    acceptance_case: AcceptanceCase,
    action: ProposalAction,
) -> None:
    case: AcceptanceCase = acceptance_case

    async def compete() -> ProposalView:
        store: SqlAlchemyProposalStore
        async with proposal_stores(case.resources.sessions).open() as store:
            await store.lock_commands()
            current: ProposalRecord = await store.get(case.record.view.proposal_id, lock=True)
            if action == "revise":
                child_id: UUID = uuid4()
                child: ProposalRecord = replace(
                    current,
                    command=current.command.model_copy(
                        update={
                            "operation_id": uuid4(),
                            "parent_proposal_id": current.view.proposal_id,
                            "feedback": "Compare the maintenance cost.",
                        }
                    ),
                    view=current.view.model_copy(
                        update={
                            "proposal_id": child_id,
                            "message_id": child_id,
                            "status": ProposalStatus.RUNNING,
                            "parent_proposal_id": current.view.proposal_id,
                            "feedback": "Compare the maintenance cost.",
                        }
                    ),
                    candidate_json=None,
                    response_json=None,
                )
                await store.claim(child, "2" * 64)
                return (await store.get(current.view.proposal_id)).view
            status: ProposalStatus = require_transition(current.view.status, action)
            view: ProposalView = current.view.model_copy(update={"status": status})
            await store.decision(view, uuid4(), "2" * 64, action)
            return view

    results: Sequence[ProposalView | BaseException] = await asyncio.gather(
        case.accept(case.command()), compete(), return_exceptions=True
    )
    winners: list[ProposalView] = [item for item in results if isinstance(item, ProposalView)]
    assert len(winners) == 1
    assert sum(isinstance(item, ArchitectureFailure) for item in results) == 1
    await case.assert_durable(2 if winners[0].status == "accepted" else 1, winners[0].status)


def with_architect_scope(
    record: ProposalRecord, base: VerifiedProposalBase, actor_id: UUID
) -> ProposalRecord:
    """Trusted scope fixture; real HTTP scope writes and source I/O have separate coverage."""
    context: DesignContext = build_context(
        base.model,
        EntityRevision(record.command.requirement_id, record.command.requirement_revision),
        record.command.view_id,
        record.command.request_text,
    )
    response: DesignResponse = DesignResponse.model_validate_json(record.response_json or "")
    return replace(
        record,
        applicability_json=REVIEW.dump_json(
            checked_review(
                context,
                response,
                record.view.proposal_id,
                tuple(
                    ApplicabilityChoice(
                        kind=kind,
                        id=item.id,
                        revision=item.revision,
                        applicability=Applicability.APPLICABLE,
                        reason="The architect confirms the applicable archived fixture scope.",
                        semantic_reviewed=True,
                    )
                    for kind, item in ambiguous_obligations(context)
                ),
                audit=ApplicabilityAudit(actor_id, "Architect", datetime.now(UTC), uuid4()),
                expected_snapshot=applicability_snapshot(
                    context, response, record.view.proposal_id
                ),
            )
        ).decode(),
    )
