import asyncio
import logging
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from time import monotonic
from typing import Final
from uuid import UUID, uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from backend.test_helpers.architecture_resources import PublicationResources, publication_resources
from backend.test_helpers.proposals import WORKSPACE, proposal_record, proposal_stores, ready_record
from solution_architect_ai.application.errors.chat_errors import StorageUnavailable
from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_preflight import (
    ProposalBasePins,
    ProposalPreflight,
    VerifiedProposalBase,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignNeedsInput,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.inbound.proposal_models import (
    ProposalAction,
    ProposalCommand,
    ProposalReceipt,
    ProposalStatus,
    StartProposal,
)
from solution_architect_ai.application.models.outbound.proposal_models import ProposalRecord
from solution_architect_ai.application.protocols.inbound.proposal_protocols import (
    TaskProposalFactory,
)
from solution_architect_ai.application.protocols.outbound.execution_protocols import (
    CancellationSignal,
    TechnicalExecution,
)
from solution_architect_ai.application.protocols.outbound.proposal_protocols import ProposalExecutor
from solution_architect_ai.application.services.proposal_service import ProposalService
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel, View, ViewFolder
from solution_architect_ai.domain.architecture.requirements import Requirement
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.concurrency.generation_capacity import GenerationCapacity
from solution_architect_ai.infrastructure.concurrency.proposal_executor import (
    AsyncioProposalExecutor,
)
from solution_architect_ai.persistence.models import ChatRow
from solution_architect_ai.persistence.proposals.store import SqlAlchemyProposalStore

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


@dataclass
class ExecutionCase:
    service: ProposalService
    sessions: async_sessionmaker[AsyncSession]
    chat_id: UUID
    command: StartProposal
    execution: TechnicalExecution
    capacity: GenerationCapacity
    executor: AsyncioProposalExecutor
    model_calls: int = 0
    revalidate: Callable[[], Awaitable[None]] | None = None

    async def start(self) -> ProposalReceipt:
        return await self.service.start(self.chat_id, self.command)

    async def saved(self, proposal_id: UUID) -> ProposalRecord:
        async with asyncio.timeout(3):
            # Another transaction may make a terminal row visible before this worker exits.
            worker: asyncio.Task[None] | None = self.executor.tasks.get(proposal_id)
            if worker is not None:
                await asyncio.shield(worker)
            while True:
                store: SqlAlchemyProposalStore
                async with proposal_stores(self.sessions).open() as store:
                    record: ProposalRecord = await store.get(proposal_id)
                if record.view.status != "running":
                    return record
                await asyncio.sleep(0.01)


@pytest.fixture(name="execution_case")
async def execution_case_fixture(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> AsyncGenerator[ExecutionCase]:
    deadline: object = getattr(request, "param", None)
    if isinstance(deadline, float):
        monkeypatch.setenv("SAA_LLM__CONCURRENCY", "1")
        monkeypatch.setenv("SAA_LLM__RETRY__DEADLINE_SECONDS", str(deadline))
        monkeypatch.setenv("SAA_LLM__RETRY__REQUEST_TIMEOUT_SECONDS", str(deadline))
    resources: PublicationResources
    async with publication_resources(tmp_path, monkeypatch) as resources:
        factory: TaskProposalFactory = await resources.app.state.dishka_container.get(
            TaskProposalFactory
        )
        executor: ProposalExecutor = await resources.app.state.dishka_container.get(
            ProposalExecutor
        )
        assert isinstance(executor, AsyncioProposalExecutor)
        chat_id: UUID = uuid4()
        session: AsyncSession
        async with resources.sessions() as session, session.begin():
            session.add(ChatRow(id=chat_id, task_id=resources.binding.task_id, title="Execution"))
        base: VerifiedProposalBase = await saved_base(resources)
        requirement_ref: EntityRevision = base.pins.requirement_refs[0]
        case: ExecutionCase = ExecutionCase(
            await factory.for_task(resources.binding.task_id, write=True),
            resources.sessions,
            chat_id,
            StartProposal(
                operation_id=uuid4(),
                request_text="Assign sales reconciliation.",
                expected_version=base.pins.version,
                expected_digest=base.pins.digest,
                expected_base_head=base.pins.effective_base_head,
                expected_observed_head=base.pins.observed_head,
                requirement_id=requirement_ref.id,
                requirement_revision=requirement_ref.revision,
                view_id=base.model.views[0].id,
                confirm_evidence=True,
            ),
            await resources.app.state.dishka_container.get(TechnicalExecution),
            await resources.app.state.dishka_container.get(GenerationCapacity),
            executor,
        )

        async def load(_preflight: ProposalPreflight, *_args: object) -> VerifiedProposalBase:
            if case.model_calls and case.revalidate is not None:
                await case.revalidate()
            return base

        async def design(
            _agent: ArchitectureDesignAgent,
            _context: DesignContext,
            _profile: ModelProfile,
            budget: ExecutionBudget,
        ) -> DesignResponse:
            await budget.reserve()
            case.model_calls += 1
            return DesignResponse(
                result=DesignNeedsInput(
                    tag="needs_input",
                    question="Who owns reconciliation?",
                    gap="The system owner is unspecified.",
                    dependent_decision="Assign reconciliation to a component.",
                    available_evidence=(),
                )
            )

        monkeypatch.setattr(ArchitectureDesignAgent, "design", design)
        monkeypatch.setattr(ProposalPreflight, "load", load)
        yield case


async def saved_base(resources: PublicationResources) -> VerifiedProposalBase:
    requirement: Requirement = Requirement(
        uuid4(),
        1,
        "R-01",
        RequirementCategory.FUNCTIONAL,
        "Reconcile sales each night.",
        "Reconcile sales each night.",
        "needs_review",
    )
    folder: ViewFolder = ViewFolder(uuid4(), "Reporting")
    model: ArchitectureModel = ArchitectureModel(
        WORKSPACE,
        "Reconciliation",
        requirements=(requirement,),
        folders=(folder,),
        views=(View(uuid4(), "Components", folder.id, "Structure"),),
    )
    draft: DraftView = await resources.save_model(model, 0)
    assert draft.canonical_json is not None
    assert draft.model is not None
    head: str = draft.base_head or ""
    return VerifiedProposalBase(
        draft.model,
        ProposalBasePins(
            draft.version,
            sha256(draft.canonical_json.encode()).hexdigest(),
            head,
            head,
            head,
            head,
            resources.binding.base_main_sha or "",
            (EntityRevision(requirement.id, requirement.revision),),
        ),
    )


def generation_summary(caplog: pytest.LogCaptureFixture, proposal_id: UUID) -> str:
    summaries: list[str] = [
        line
        for line in caplog.messages
        if "proposal_generation " in line and str(proposal_id) in line
    ]
    assert len(summaries) == 1
    return summaries[0]


@pytest.mark.parametrize("execution_case", [0.5], indirect=True)
async def test_queue_deadline_prevents_model_use_and_replay_cannot_duplicate_the_attempt(
    execution_case: ExecutionCase, caplog: pytest.LogCaptureFixture
) -> None:
    async with execution_case.capacity.hold():
        receipt: ProposalReceipt = await execution_case.start()
        saved: ProposalRecord = await execution_case.saved(receipt.proposal_id)

    assert saved.view.status == ProposalStatus.FAILED
    assert saved.view.diagnostics == ("deadline_exceeded",)
    assert saved.response_json is None
    assert saved.candidate_json is None
    assert execution_case.model_calls == 0
    replay: ProposalReceipt = await execution_case.start()
    assert replay.proposal_id == receipt.proposal_id
    assert replay.status == ProposalStatus.FAILED
    assert await execution_case.service.messages(execution_case.chat_id) == (receipt.proposal_id,)
    summary: str = generation_summary(caplog, receipt.proposal_id)
    assert "stage=queue" in summary
    assert "reason=deadline_exceeded" in summary
    assert "attempt=0" in summary
    assert "queue_ms=" in summary
    assert "request_timeout_ms=500" in summary


@pytest.mark.parametrize("stage", ["generator", "preview", "validation", "persistence"])
async def test_unexpected_stage_failure_is_durable_and_sanitized(
    execution_case: ExecutionCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    stage: str,
) -> None:
    def unexpected_failure(*_args: object) -> None:
        raise RuntimeError("Sensitive provider response and SQL parameters")

    async def unexpected_async_failure(*args: object) -> None:
        unexpected_failure(*args)

    if stage == "generator":
        monkeypatch.setattr(ArchitectureDesignAgent, "design", unexpected_async_failure)
    if stage == "preview":
        monkeypatch.setattr(
            "solution_architect_ai.application.internal.workflows.proposals.generation.preview",
            unexpected_failure,
        )
    if stage == "validation":
        execution_case.revalidate = unexpected_async_failure
    if stage == "persistence":
        monkeypatch.setattr(SqlAlchemyProposalStore, "finish", unexpected_async_failure)
    view: ProposalReceipt = await execution_case.start()

    saved: ProposalRecord = await execution_case.saved(view.proposal_id)
    assert saved.view.status == "failed"
    assert saved.view.diagnostics == ("proposal_execution_failed",)
    assert saved.candidate_json is None
    assert saved.response_json is None
    assert "RuntimeError" in caplog.text
    assert "unexpected_failure" in caplog.text
    assert "Sensitive provider response and SQL parameters" not in caplog.text
    summary: str = generation_summary(caplog, view.proposal_id)
    assert f"stage={stage}" in summary
    assert "reason=proposal_execution_failed" in summary
    assert "elapsed_ms=" in summary
    assert "Reconcile sales" not in caplog.text


@pytest.mark.parametrize("sqlstate", ["40001", "57P01"])
async def test_transient_postgres_write_reuses_the_obtained_model_result(
    execution_case: ExecutionCase,
    monkeypatch: pytest.MonkeyPatch,
    sqlstate: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    finish: Callable[[SqlAlchemyProposalStore, ProposalRecord], Awaitable[bool]] = (
        SqlAlchemyProposalStore.finish
    )
    transaction_lost: asyncio.Event = asyncio.Event()

    async def finish_after_transient_error(
        store: SqlAlchemyProposalStore, result: ProposalRecord
    ) -> bool:
        finished: bool = await finish(store, result)
        if not transaction_lost.is_set():
            transaction_lost.set()
            await store.session.execute(
                text(
                    f"DO $$ BEGIN RAISE EXCEPTION 'Transient error' USING ERRCODE = '{sqlstate}'; END $$"
                )
            )
        return finished

    monkeypatch.setattr(SqlAlchemyProposalStore, "finish", finish_after_transient_error)

    view: ProposalReceipt = await execution_case.start()

    saved: ProposalRecord = await execution_case.saved(view.proposal_id)
    assert transaction_lost.is_set()
    assert saved.view.status == "needs_input"
    assert saved.view.question == "Who owns reconciliation?"
    assert saved.response_json is not None
    assert execution_case.model_calls == 1
    summary: str = generation_summary(caplog, view.proposal_id)
    assert "stage=persistence" in summary
    assert "attempt=1" in summary
    assert "result=needs_input" in summary
    assert "persistence_ms=" in summary
    assert "generator_ms=" in summary
    assert "Who owns reconciliation?" not in caplog.text


async def test_result_losing_to_a_competing_expiry_is_not_reported_as_saved(
    execution_case: ExecutionCase,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    finish: Callable[[SqlAlchemyProposalStore, ProposalRecord], Awaitable[bool]] = (
        SqlAlchemyProposalStore.finish
    )

    async def lose_race(store: SqlAlchemyProposalStore, result: ProposalRecord) -> bool:
        competing: SqlAlchemyProposalStore
        async with proposal_stores(execution_case.sessions).open() as competing:
            await competing.fail(
                result.view.proposal_id, ProposalStatus.FAILED, "deadline_exceeded"
            )
        return await finish(store, result)

    monkeypatch.setattr(SqlAlchemyProposalStore, "finish", lose_race)
    view: ProposalReceipt = await execution_case.start()
    saved: ProposalRecord = await execution_case.saved(view.proposal_id)
    assert saved.view.status == ProposalStatus.FAILED
    assert saved.view.diagnostics == ("deadline_exceeded",)
    assert saved.response_json is None
    assert execution_case.model_calls == 1
    summary: str = generation_summary(caplog, view.proposal_id)
    assert "stage=persistence" in summary
    assert "reason=not_running_or_expired" in summary
    assert "result=needs_input" not in summary


@dataclass
class RevalidationDeadline:
    validating: asyncio.Event
    stopped: asyncio.Event
    execution: AsyncioTechnicalExecution

    async def run[T](
        self,
        operation: Callable[[], Awaitable[T]],
        *,
        deadline: float | None = None,
        timeout: float | None = None,  # noqa: ASYNC109 - implements the execution port.
        cancellation: CancellationSignal | None = None,
    ) -> T:
        if timeout is not None:
            return await self.execution.run(
                operation, deadline=deadline, timeout=timeout, cancellation=cancellation
            )
        assert deadline is not None
        assert deadline > monotonic()
        generation: asyncio.Future[T] = asyncio.ensure_future(operation())
        try:
            # Admission uses real PostgreSQL; its latency must not consume this stage's timer.
            await self.validating.wait()
            return await self.execution.run(
                lambda: generation, deadline=monotonic() + 0.25, cancellation=cancellation
            )
        except TimeoutError:
            assert self.stopped.is_set()
            raise
        finally:
            generation.cancel()
            await asyncio.gather(generation, return_exceptions=True)


async def test_deadline_ends_stalled_base_revalidation(
    execution_case: ExecutionCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    validating: asyncio.Event = asyncio.Event()
    stopped: asyncio.Event = asyncio.Event()
    execution: RevalidationDeadline = RevalidationDeadline(
        validating, stopped, AsyncioTechnicalExecution()
    )

    async def stall_validation() -> None:
        validating.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopped.set()

    execution_case.revalidate = stall_validation
    monkeypatch.setattr(execution_case.execution, "run", execution.run)
    view: ProposalReceipt = await execution_case.start()

    await asyncio.wait_for(stopped.wait(), 2)
    saved: ProposalRecord = await execution_case.saved(view.proposal_id)
    assert validating.is_set()
    assert saved.view.status == "failed"
    assert saved.view.diagnostics == ("deadline_exceeded",)
    assert saved.response_json is None


async def test_transient_revalidation_reuses_the_obtained_model_result(
    execution_case: ExecutionCase,
) -> None:
    unavailable: asyncio.Event = asyncio.Event()

    async def validate_after_transient_error() -> None:
        if not unavailable.is_set():
            unavailable.set()
            raise StorageUnavailable("database_unavailable")

    execution_case.revalidate = validate_after_transient_error
    view: ProposalReceipt = await execution_case.start()

    saved: ProposalRecord = await execution_case.saved(view.proposal_id)
    assert unavailable.is_set()
    assert saved.view.status == "needs_input"
    assert execution_case.model_calls == 1


async def test_unowned_attempt_expires_without_restart(execution_case: ExecutionCase) -> None:
    record: ProposalRecord = expired_record(execution_case.chat_id)
    store: SqlAlchemyProposalStore
    async with proposal_stores(execution_case.sessions).open() as store:
        await store.claim(record, "1" * 64)

    saved: ProposalRecord = await execution_case.saved(record.view.proposal_id)

    assert saved.view.status == "failed"
    assert saved.view.diagnostics == ("deadline_exceeded",)
    async with proposal_stores(execution_case.sessions).open() as store:
        assert not await store.finish(ready_record(record))
    assert await execution_case.saved(record.view.proposal_id) == saved


async def test_result_written_after_deadline_expires_even_before_sweep(
    execution_case: ExecutionCase,
) -> None:
    record: ProposalRecord = expired_record(execution_case.chat_id)
    store: SqlAlchemyProposalStore
    async with proposal_stores(execution_case.sessions).open() as store:
        await store.claim(record, "1" * 64)
        assert not await store.finish(ready_record(record))

    saved: ProposalRecord = await execution_case.saved(record.view.proposal_id)
    assert saved.view.status == "failed"
    assert saved.view.diagnostics == ("deadline_exceeded",)
    assert saved.candidate_json is None
    assert saved.response_json is None


def expired_record(chat_id: UUID) -> ProposalRecord:
    return replace(proposal_record(chat_id), deadline=datetime.now(UTC) - timedelta(seconds=1))


async def test_cancellation_wins_over_retry_of_obtained_model_result(
    execution_case: ExecutionCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    finish: Callable[[SqlAlchemyProposalStore, ProposalRecord], Awaitable[bool]] = (
        SqlAlchemyProposalStore.finish
    )
    first_write: asyncio.Event = asyncio.Event()
    retry: asyncio.Event = asyncio.Event()

    async def block_result_write(_store: SqlAlchemyProposalStore, _result: ProposalRecord) -> bool:
        if not first_write.is_set():
            first_write.set()
            raise StorageUnavailable("database_unavailable")
        retry.set()
        await asyncio.Event().wait()
        return False

    monkeypatch.setattr(SqlAlchemyProposalStore, "finish", block_result_write)
    view: ProposalReceipt = await execution_case.start()
    await asyncio.wait_for(retry.wait(), 2)

    await execution_case.service.decide(
        view.proposal_id,
        ProposalAction.CANCEL,
        ProposalCommand(
            operation_id=uuid4(), expected_version=execution_case.command.expected_version
        ),
    )

    saved: ProposalRecord = await execution_case.saved(view.proposal_id)
    assert saved.view.status == "cancelled"
    assert saved.candidate_json is None
    assert saved.response_json is None
    assert execution_case.model_calls == 1
    store: SqlAlchemyProposalStore
    async with proposal_stores(execution_case.sessions).open() as store:
        assert not await finish(store, ready_record(saved))
