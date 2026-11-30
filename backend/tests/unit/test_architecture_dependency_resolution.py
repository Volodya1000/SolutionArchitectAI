from collections.abc import AsyncIterator
from typing import Annotated, Final
from unittest.mock import Mock
from uuid import UUID

import httpx
import pytest
from dishka import AsyncContainer, Provider, Scope, make_async_container, provide
from dishka.integrations.fastapi import setup_dishka
from fastapi import Depends, FastAPI

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.protocols.inbound.architecture_protocols import (
    TaskArchitectureAnalysisFactory,
    TaskArchitectureFactory,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.di.main import create_app
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from solution_architect_ai.presentation.dependencies.architecture import read_architecture_service

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio]
TASK: Final[UUID] = UUID(int=1)
VIEW: Final[str] = "00000000-0000-0000-0000-000000000002"


class BoundaryFactory:
    def __init__(self) -> None:
        self.calls: list[tuple[UUID, bool]] = []
        self.missing: bool = True
        self.service: ArchitectureService = ArchitectureService(
            Mock(spec=StoreContext[ArchitectureStore]),
            JsonArchitectureCodec(),
            ActorContext.local(TASK),
            UUID(int=3),
        )

    async def for_task(self, task_id: UUID, *, write: bool = False) -> ArchitectureService:
        self.calls.append((task_id, write))
        if self.missing:
            raise Missing("task")
        return self.service

    async def analysis_for_task(
        self, task_id: UUID, *, write: bool = False
    ) -> ArchitectureAnalysisService:
        self.calls.append((task_id, write))
        raise Missing("task")


class BoundaryProvider(Provider):
    def __init__(self, factory: BoundaryFactory) -> None:
        super().__init__()
        self.factory: BoundaryFactory = factory

    @provide(scope=Scope.APP)
    def drafts(self) -> TaskArchitectureFactory:
        return self.factory

    @provide(scope=Scope.APP)
    def analysis(self) -> TaskArchitectureAnalysisFactory:
        return self.factory


@pytest.fixture(name="boundary")
async def boundary_fixture() -> AsyncIterator[tuple[FastAPI, BoundaryFactory]]:
    app: FastAPI = create_app()
    original: AsyncContainer = app.state.dishka_container
    factory: BoundaryFactory = BoundaryFactory()
    container: AsyncContainer = make_async_container(BoundaryProvider(factory))
    app.state.dishka_container = container
    try:
        yield app, factory
    finally:
        await container.close()
        await original.close()


@pytest.mark.parametrize(
    ("method", "suffix", "locations"),
    [
        ("PUT", "/architecture-draft", [["body", "expected_version"], ["body", "model_json"]]),
        (
            "POST",
            "/architecture-draft/commands",
            [["body", "expected_version"], ["body", "commands"]],
        ),
        (
            "POST",
            "/architecture-draft/import-analysis",
            [
                ["body", name]
                for name in (
                    "operation_id",
                    "expected_version",
                    "run_id",
                    "expected_cycle",
                    "expected_resume_version",
                )
            ],
        ),
        ("GET", "/architecture-draft/revisions/bad", [["path", "version"]]),
        (
            "GET",
            "/architecture-draft/views/bad?version=0",
            [["path", "view_id"], ["query", "version"]],
        ),
        ("GET", f"/architecture-draft/views/{VIEW}?version=0", [["query", "version"]]),
        (
            "GET",
            "/architecture/analyses/bad/artifacts/A-99?cycle=-1",
            [["path", "run_id"], ["path", "artifact"], ["query", "cycle"]],
        ),
    ],
)
async def test_validation_precedes_authorization_without_duplicate_errors(
    boundary: tuple[FastAPI, BoundaryFactory], method: str, suffix: str, locations: list[list[str]]
) -> None:
    app: FastAPI
    factory: BoundaryFactory
    app, factory = boundary
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.request(
            method, f"/api/tasks/{TASK}{suffix}", json={} if method != "GET" else None
        )
    assert response.status_code == 422, response.text
    assert [error["loc"] for error in response.json()["detail"]] == locations
    assert factory.calls == []


@pytest.mark.parametrize(
    ("method", "suffix", "body", "write"),
    [
        ("GET", "/architecture-draft", None, False),
        ("GET", "/architecture-draft/last-valid", None, False),
        ("GET", "/architecture-draft/revisions/1", None, False),
        ("GET", f"/architecture-draft/views/{VIEW}", None, False),
        ("PUT", "/architecture-draft", {"expected_version": 0, "model_json": "{}"}, True),
        (
            "POST",
            "/architecture-draft/commands",
            {
                "expected_version": 1,
                "commands": [{"kind": "rename_object", "object_id": VIEW, "name": "X"}],
            },
            True,
        ),
        (
            "POST",
            "/architecture-draft/import-analysis",
            {
                "operation_id": VIEW,
                "expected_version": 0,
                "run_id": VIEW,
                "expected_cycle": 0,
                "expected_resume_version": 0,
            },
            True,
        ),
        ("GET", f"/architecture/analyses/{VIEW}/artifacts/A-01", None, False),
    ],
)
async def test_valid_input_authorizes_once_with_operation_access(
    boundary: tuple[FastAPI, BoundaryFactory],
    method: str,
    suffix: str,
    body: dict[str, object] | None,
    write: bool,
) -> None:
    app: FastAPI
    factory: BoundaryFactory
    app, factory = boundary
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response: httpx.Response = await client.request(
            method, f"/api/tasks/{TASK}{suffix}", json=body
        )
    assert response.status_code == 404, response.text
    assert response.json() == {"code": "not_found"}
    assert factory.calls == [(TASK, write)]


async def test_cached_dependency_contains_a_reusable_ready_service() -> None:
    factory: BoundaryFactory = BoundaryFactory()
    factory.missing = False
    app: FastAPI = FastAPI()

    @app.get("/{task_id}")
    async def inspect_cached_service(
        first: Annotated[object, Depends(read_architecture_service)],
        second: Annotated[object, Depends(read_architecture_service)],
    ) -> bool:
        return first is second and isinstance(first, ArchitectureService)

    container: AsyncContainer = make_async_container(BoundaryProvider(factory))
    setup_dishka(container, app)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response: httpx.Response = await client.get(f"/{TASK}")
        assert response.status_code == 200
        assert response.json() is True
        assert factory.calls == [(TASK, False)]
    finally:
        await container.close()
