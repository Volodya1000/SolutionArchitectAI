from collections.abc import AsyncIterator
from dataclasses import replace
from typing import Final
from unittest.mock import MagicMock, Mock
from uuid import UUID

import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import async_sessionmaker

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.proposals.discussion_review import (
    DiscussionFiles,
)
from solution_architect_ai.application.internal.architecture.proposals.proposal_runtime import (
    ProposalRuntime,
)
from solution_architect_ai.application.internal.architecture.runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.task_models import (
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitecturePublicationFactory,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.protocols.outbound.publication_runner_protocols import (
    PublicationCommandRunner,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.protocols.outbound.task_protocols import TaskStore
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.draft_base_service import DraftBaseService
from solution_architect_ai.application.services.task_service import TaskService
from solution_architect_ai.di.main import create_app
from solution_architect_ai.di.providers.architecture import (
    ScopedArchitectureFactory,
    TaskContextResolver,
)
from solution_architect_ai.di.providers.proposals import ScopedProposalFactory
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]
TASK: Final[UUID] = UUID(int=1)
IDENTIFIER: Final[str] = str(UUID(int=2))
SHA: Final[str] = "a" * 40
PREFIX: Final[str] = f"/api/tasks/{TASK}"
INITIALIZE: Final[dict[str, object]] = {"operation_id": IDENTIFIER}
PUBLISH: Final[dict[str, object]] = {
    "operation_id": IDENTIFIER,
    "draft_version": 1,
    "expected_head": SHA,
    "reason": "Reviewed publication",
}
ACCEPT: Final[dict[str, object]] = {
    "operation_id": IDENTIFIER,
    "expected_version": 1,
    "old_base": None,
    "new_head": SHA,
    "reviewed_diff_digest": "reviewed-diff",
}


class BoundaryPublicationFactory:
    def __init__(self) -> None:
        self.calls: list[tuple[str, UUID, bool]] = []

    async def publication_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> ArchitecturePublicationService:
        self.calls.append(("publication", task_id, write))
        raise Missing("task")

    async def history_for_task(self, task_id: UUID) -> ArchitectureHistoryService:
        self.calls.append(("history", task_id, False))
        raise Missing("task")

    async def base_for_task(self, task_id: UUID, *, write: bool = False) -> DraftBaseService:
        self.calls.append(("base", task_id, write))
        raise Missing("task")


class PublicationProvider(Provider):
    def __init__(self, factory: TaskArchitecturePublicationFactory) -> None:
        super().__init__()
        self.factory: TaskArchitecturePublicationFactory = factory

    @provide(scope=Scope.APP)
    def publications(self) -> TaskArchitecturePublicationFactory:
        return self.factory


@pytest.fixture(name="boundary")
async def boundary_fixture() -> AsyncIterator[tuple[FastAPI, BoundaryPublicationFactory]]:
    app: FastAPI = create_app()
    original: AsyncContainer = app.state.dishka_container
    factory: BoundaryPublicationFactory = BoundaryPublicationFactory()
    container: AsyncContainer = make_async_container(PublicationProvider(factory))
    app.state.dishka_container = container
    try:
        yield app, factory
    finally:
        await container.close()
        await original.close()


@pytest.mark.parametrize(
    ("method", "path", "body", "locations"),
    [
        ("GET", "/api/tasks/bad/architecture", None, [["path", "task_id"]]),
        ("POST", f"{PREFIX}/architecture/initialize", {}, [["body", "operation_id"]]),
        (
            "POST",
            f"{PREFIX}/architecture/publications",
            {},
            [
                ["body", name]
                for name in ("operation_id", "draft_version", "expected_head", "reason")
            ],
        ),
        ("GET", f"{PREFIX}/architecture/operations/bad", None, [["path", "operation_id"]]),
        ("GET", f"{PREFIX}/architecture/revisions/main", None, [["path", "sha"]]),
        (
            "GET",
            f"{PREFIX}/architecture/diff?from=main&to=main",
            None,
            [["query", "from"], ["query", "to"]],
        ),
        (
            "GET",
            f"{PREFIX}/architecture/revisions/main/artifacts/bad",
            None,
            [["path", "sha"], ["path", "artifact"]],
        ),
        ("GET", f"{PREFIX}/architecture-draft/base-review?head=main", None, [["query", "head"]]),
        (
            "POST",
            f"{PREFIX}/architecture-draft/accept-base",
            {},
            [
                ["body", name]
                for name in (
                    "operation_id",
                    "expected_version",
                    "old_base",
                    "new_head",
                    "reviewed_diff_digest",
                )
            ],
        ),
        (
            "GET",
            f"{PREFIX}/architecture/revisions/main/sources/bad/bad",
            None,
            [["path", "sha"], ["path", "source_id"], ["path", "part"]],
        ),
        (
            "GET",
            f"{PREFIX}/architecture-draft/revisions/bad/sources/bad/bad",
            None,
            [["path", "version"], ["path", "source_id"], ["path", "part"]],
        ),
    ],
)
async def test_invalid_publication_input_does_not_resolve_factory(
    boundary: tuple[FastAPI, BoundaryPublicationFactory],
    method: str,
    path: str,
    body: dict[str, object] | None,
    locations: list[list[str]],
) -> None:
    app: FastAPI
    factory: BoundaryPublicationFactory
    app, factory = boundary
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.request(method, path, json=body)

    assert response.status_code == 422, response.text
    assert [error["loc"] for error in response.json()["detail"]] == locations
    assert factory.calls == []


@pytest.mark.parametrize(
    ("method", "suffix", "body", "factory_method", "write"),
    [
        ("POST", "/architecture/initialize", INITIALIZE, "publication", True),
        ("POST", "/architecture/publications", PUBLISH, "publication", True),
        ("GET", "/architecture", None, "history", False),
        ("GET", f"/architecture/operations/{IDENTIFIER}", None, "publication", False),
        ("GET", f"/architecture/revisions/{SHA}", None, "history", False),
        ("GET", f"/architecture/diff?from={SHA}&to={SHA}", None, "history", False),
        ("GET", f"/architecture/revisions/{SHA}/artifacts/A-01", None, "history", False),
        ("GET", f"/architecture-draft/base-review?head={SHA}", None, "base", False),
        ("POST", "/architecture-draft/accept-base", ACCEPT, "base", True),
        (
            "GET",
            f"/architecture/revisions/{SHA}/sources/{IDENTIFIER}/content",
            None,
            "history",
            False,
        ),
        (
            "GET",
            f"/architecture-draft/revisions/1/sources/{IDENTIFIER}/parsed",
            None,
            "history",
            False,
        ),
    ],
)
async def test_publication_requests_resolve_with_operation_access(
    boundary: tuple[FastAPI, BoundaryPublicationFactory],
    method: str,
    suffix: str,
    body: dict[str, object] | None,
    factory_method: str,
    write: bool,
) -> None:
    app: FastAPI
    factory: BoundaryPublicationFactory
    app, factory = boundary
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.request(method, f"{PREFIX}{suffix}", json=body)

    assert response.status_code == 404, response.text
    assert response.json() == {"code": "not_found"}
    assert factory.calls == [(factory_method, TASK, write)]


def task_resolver(*, can_write: bool, git_state: TaskGitState) -> tuple[TaskContextResolver, Mock]:
    actor: ActorContext = replace(ActorContext.local(TASK), can_write=can_write)
    store: Mock = Mock(spec=TaskStore)
    store.resolve_task.return_value = TaskBinding(
        TASK, UUID(int=3), UUID(int=4), UUID(int=5), f"refs/heads/task/{TASK}", SHA, SHA, git_state
    )
    context: MagicMock = MagicMock(spec=StoreContext)
    context.open.return_value.__aenter__.return_value = store
    return TaskContextResolver(
        Mock(spec=async_sessionmaker), actor, TaskService(context, actor, UUID(int=3))
    ), store


def publication_runtime() -> PublicationRuntime:
    return PublicationRuntime(
        Mock(spec=ArchitectureRepository),
        Mock(spec=RepositoryLock),
        Mock(spec=SourcePinService),
        Mock(spec=PublicationObserver),
        Mock(spec=PublicationCommandRunner),
    )


def publication_factory(resolver: TaskContextResolver) -> ScopedArchitectureFactory:
    return ScopedArchitectureFactory(resolver, JsonArchitectureCodec(), publication_runtime())


@pytest.mark.parametrize(
    ("suffix", "body"),
    [
        ("/architecture/initialize", INITIALIZE),
        ("/architecture/publications", PUBLISH),
        ("/architecture-draft/accept-base", ACCEPT),
    ],
)
async def test_reader_cannot_write_through_publication_dependencies(
    suffix: str, body: dict[str, object]
) -> None:
    resolver: TaskContextResolver
    store: Mock
    resolver, store = task_resolver(can_write=False, git_state=TaskGitState.READY)
    factory: ScopedArchitectureFactory = publication_factory(resolver)
    app: FastAPI = create_app()
    original: AsyncContainer = app.state.dishka_container
    container: AsyncContainer = make_async_container(PublicationProvider(factory))
    app.state.dishka_container = container
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://reader"
        ) as client:
            response: httpx.Response = await client.post(f"{PREFIX}{suffix}", json=body)
        assert response.status_code == 403, response.text
        assert response.json() == {"code": "permission_denied"}
        store.resolve_task.assert_awaited_once_with(TASK, ActorContext.local(TASK).id, UUID(int=3))
    finally:
        await container.close()
        await original.close()


async def test_publication_write_authorization_allows_reconciliation_recovery() -> None:
    resolver: TaskContextResolver = task_resolver(
        can_write=True, git_state=TaskGitState.RECONCILIATION_REQUIRED
    )[0]
    factory: ScopedArchitectureFactory = publication_factory(resolver)

    publication: ArchitecturePublicationService = await factory.publication_for_task(
        TASK, write=True
    )
    await factory.base_for_task(TASK, write=True)

    assert publication.binding.git_state == TaskGitState.RECONCILIATION_REQUIRED
    with pytest.raises(ArchitectureFailure, match="Reconcile this task"):
        await factory.for_task(TASK, write=True)


async def test_building_draft_base_resolves_task_once() -> None:
    resolver: TaskContextResolver
    store: Mock
    resolver, store = task_resolver(can_write=True, git_state=TaskGitState.READY)

    await publication_factory(resolver).base_for_task(TASK, write=True)

    store.resolve_task.assert_awaited_once()


async def test_building_proposal_resolves_task_once() -> None:
    resolver: TaskContextResolver
    store: Mock
    resolver, store = task_resolver(can_write=True, git_state=TaskGitState.READY)
    factory: ScopedProposalFactory = ScopedProposalFactory(
        resolver,
        Mock(spec=async_sessionmaker),
        Mock(spec=ProposalRuntime),
        JsonArchitectureCodec(),
        publication_runtime(),
        Mock(spec=DiscussionFiles),
    )

    await factory.for_task(TASK, write=True)

    store.resolve_task.assert_awaited_once()
