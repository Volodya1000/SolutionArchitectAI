"""Prepare or reopen the persistent stage 6 synthetic demo through application APIs."""

import argparse
import asyncio
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit
from uuid import UUID, uuid5

import httpx
from dishka import AsyncContainer
from fastapi import FastAPI
from pydantic import JsonValue, TypeAdapter

from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    ImportDraft,
)
from solution_architect_ai.application.models.inbound.chat_dto import ChatView
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationView,
)
from solution_architect_ai.application.models.inbound.document_dto import (
    DocumentVersionView,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    ExtractionView,
)
from solution_architect_ai.application.models.inbound.publication_models import (
    OperationOutcome,
    OperationView,
    PublicationResult,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.services.workspace_publication_service import (
    WorkspacePublicationService,
)
from solution_architect_ai.di.main import create_app
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.runs import RunStatus
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec
from tools.design_demo_model import (
    DEMO_NAMESPACE,
    DEMO_TITLE,
    DEMO_VERSION,
    VIEW_NAME,
    build_demo_model,
    is_demo_model,
)

TASK_ID: Final[UUID] = UUID("10000000-0000-4000-8000-000000000002")
PROJECT_ID: Final[UUID] = UUID("10000000-0000-4000-8000-000000000001")
TASK_ROOT: Final[str] = f"/api/tasks/{TASK_ID}"
SOURCE: Final[Path] = Path(__file__).with_name("design_demo_data") / "reporting.md"
CHAT_LIST: Final[TypeAdapter[list[ChatView]]] = TypeAdapter(list[ChatView])
STATUS_ADAPTER: Final[TypeAdapter[TaskArchitectureStatus]] = TypeAdapter(TaskArchitectureStatus)


@dataclass(frozen=True)
class DemoReport:
    chat: ChatView
    draft: DraftView
    status: TaskArchitectureStatus
    reused: bool


class DemoArguments(argparse.Namespace):
    frontend_url: str
    api: str | None
    timeout: float


def operation_id(action: str) -> UUID:
    return uuid5(DEMO_NAMESPACE, f"{DEMO_VERSION}/{action}")


async def request(
    client: httpx.AsyncClient, method: str, path: str, body: JsonValue = None
) -> httpx.Response:
    response: httpx.Response = await client.request(method, path, json=body)
    response.raise_for_status()
    return response


async def current_draft(client: httpx.AsyncClient) -> DraftView | None:
    response: httpx.Response = await client.get(TASK_ROOT + "/architecture-draft")
    if response.status_code == 404:
        return None
    response.raise_for_status()
    return DraftView.model_validate_json(response.content)


def imported_demo_analysis(draft: DraftView) -> bool:
    digest: str = sha256(SOURCE.read_bytes()).hexdigest()
    return (
        draft.model is not None
        and draft.model.analysis is not None
        and bool(draft.model.analysis.sources)
        and all(pin.sha256 == digest for pin in draft.model.analysis.sources)
    )


def ensure_demo_draft(draft: DraftView | None) -> None:
    if draft is not None and (
        draft.model is None or not (is_demo_model(draft.model) or imported_demo_analysis(draft))
    ):
        raise RuntimeError(
            "This task already has an unrelated draft. Use a separate demo database and storage roots; "
            "prepare never replaces an existing architecture."
        )


async def read_report(client: httpx.AsyncClient, chat: ChatView, *, reused: bool) -> DemoReport:
    draft: DraftView | None = await current_draft(client)
    if draft is None or draft.model is None or not is_demo_model(draft.model):
        raise RuntimeError("The named demo chat has no matching demo draft; nothing was changed")
    status: TaskArchitectureStatus = STATUS_ADAPTER.validate_json(
        (await request(client, "GET", TASK_ROOT + "/architecture")).content
    )
    return DemoReport(chat, draft, status, reused)


async def initialize_task(
    client: httpx.AsyncClient, workspace: WorkspacePublicationService | None
) -> None:
    binding: TaskBinding = TypeAdapter(TaskBinding).validate_json(
        (await request(client, "GET", TASK_ROOT)).content
    )
    if binding.git_state == TaskGitState.READY:
        return
    if binding.git_state not in (TaskGitState.UNINITIALIZED, TaskGitState.INITIALIZING):
        raise RuntimeError("The demo task requires Git reconciliation before preparation")
    if workspace is None:
        raise RuntimeError(
            "The external API task is not initialized. Run prepare without --api once with "
            "the same isolated application configuration to provision its repository."
        )
    await workspace.provision_project(PROJECT_ID)
    await request(
        client,
        "POST",
        TASK_ROOT + "/architecture/initialize",
        {
            "operation_id": str(operation_id("initialize")),
        },
    )


async def poll_extraction(client: httpx.AsyncClient, run_id: UUID) -> ExtractionView:
    while True:
        extraction: ExtractionView = ExtractionView.model_validate_json(
            (await request(client, "GET", f"/api/extractions/{run_id}")).content
        )
        if extraction.status == RunStatus.COMPLETED:
            return extraction
        if extraction.status.terminal or extraction.status == RunStatus.WAITING_INPUT:
            raise RuntimeError(
                f"Analysis {run_id} stopped with {extraction.status}: "
                f"{extraction.error_code or 'review its questions in the application'}. "
                "No architecture catalogue was installed."
            )
        await asyncio.sleep(0.2)


async def import_analysis(client: httpx.AsyncClient, time_limit: float) -> DraftView:
    uploaded: httpx.Response = await client.post(
        "/api/documents",
        params={"operation_id": str(operation_id("upload")), "filename": SOURCE.name},
        content=SOURCE.read_bytes(),
        headers={"Content-Type": "text/markdown"},
    )
    uploaded.raise_for_status()
    version: DocumentVersionView = DocumentVersionView.model_validate_json(uploaded.content)
    started: ExtractionView = ExtractionView.model_validate_json(
        (
            await request(
                client,
                "POST",
                "/api/extractions",
                {
                    "operation_id": str(operation_id("extract")),
                    "version_ids": [str(version.version_id)],
                    "answer_history_mode": "new",
                    "analysis_scope": "Извлечь R-01, R-06, ARCH-02 и каждый явный факт CAT-*, сохраняя точную цитату; каталог дан как подтверждённые исходные факты.",
                },
            )
        ).content
    )
    async with asyncio.timeout(time_limit):
        await poll_extraction(client, started.id)
    clarification: ClarificationView = ClarificationView.model_validate_json(
        (
            await request(
                client,
                "GET",
                f"/api/extractions/{started.id}/clarifications",
            )
        ).content
    )
    return DraftView.model_validate_json(
        (
            await request(
                client,
                "POST",
                TASK_ROOT + "/architecture-draft/import-analysis",
                {
                    "operation_id": str(operation_id("import-analysis")),
                    "expected_version": 0,
                    "run_id": str(started.id),
                    "expected_cycle": clarification.cycle,
                    "expected_resume_version": clarification.resume_version,
                },
            )
        ).content
    )


async def install_catalogue(client: httpx.AsyncClient, draft: DraftView) -> DraftView:
    if draft.model is None or not draft.validation.valid:
        raise RuntimeError("The imported current analysis is not structurally valid")
    if is_demo_model(draft.model):
        return draft
    model: ArchitectureModel = build_demo_model(draft.model, TASK_ID)
    command: ImportDraft = ImportDraft(
        expected_version=draft.version, model_json=JsonArchitectureCodec().encode(model)
    )
    saved: DraftView = DraftView.model_validate_json(
        (
            await request(
                client,
                "PUT",
                TASK_ROOT + "/architecture-draft",
                command.model_dump(mode="json"),
            )
        ).content
    )
    if not saved.validation.valid:
        raise RuntimeError(
            "The demo catalogue failed structural validation; inspect the current draft"
        )
    return saved


async def publish_baseline(client: httpx.AsyncClient, draft: DraftView, time_limit: float) -> None:
    status: TaskArchitectureStatus = STATUS_ADAPTER.validate_json(
        (await request(client, "GET", TASK_ROOT + "/architecture")).content
    )
    if status.published_draft_version == draft.version:
        return
    if status.published_draft_version is not None:
        raise RuntimeError(
            "The task already has a different publication; prepare will not publish later work"
        )
    response: httpx.Response = await request(
        client,
        "POST",
        TASK_ROOT + "/architecture/publications",
        {
            "operation_id": str(operation_id("publish-baseline")),
            "draft_version": draft.version,
            "expected_head": status.binding.head_sha,
            "reason": "Синтетическая исходная модель этапа 6: каталог и принятый анализ до предложения",
        },
    )
    if response.status_code != 202:
        PublicationResult.model_validate_json(response.content)
        return
    async with asyncio.timeout(time_limit):
        await poll_publication(client)


async def poll_publication(client: httpx.AsyncClient) -> None:
    while True:
        operation: OperationView = OperationView.model_validate_json(
            (
                await request(
                    client,
                    "GET",
                    TASK_ROOT + f"/architecture/operations/{operation_id('publish-baseline')}",
                )
            ).content
        )
        if operation.outcome == OperationOutcome.SUCCEEDED:
            return
        if operation.outcome != OperationOutcome.PENDING:
            raise RuntimeError(
                "Baseline publication stopped; review its saved operation before retrying"
            )
        await asyncio.sleep(0.2)


async def existing_demo(client: httpx.AsyncClient) -> DemoReport | None:
    chats: list[ChatView] = CHAT_LIST.validate_json(
        (await request(client, "GET", "/api/chats")).content
    )
    matches: list[ChatView] = [
        chat for chat in chats if chat.title == DEMO_TITLE and chat.task_id == TASK_ID
    ]
    if len(matches) > 1:
        raise RuntimeError("More than one named demo chat exists; prepare made no changes")
    if matches:
        return await read_report(client, matches[0], reused=True)
    return None


async def prepare(
    client: httpx.AsyncClient,
    workspace: WorkspacePublicationService | None = None,
    *,
    time_limit: float = 180,
) -> DemoReport:
    existing: DemoReport | None = await existing_demo(client)
    if existing is not None:
        return existing
    draft: DraftView | None = await current_draft(client)
    ensure_demo_draft(draft)
    await initialize_task(client, workspace)
    if draft is None:
        draft = await import_analysis(client, time_limit)
    draft = await install_catalogue(client, draft)
    await publish_baseline(client, draft, time_limit)
    chat: ChatView = ChatView.model_validate_json(
        (
            await request(
                client,
                "POST",
                "/api/chats",
                {"title": DEMO_TITLE},
            )
        ).content
    )
    return await read_report(client, chat, reused=False)


def print_report(report: DemoReport, frontend_url: str) -> None:
    print(f"Обычный чат: {frontend_url.rstrip('/')}/chats/{report.chat.id}")
    print(
        "Открыта прежняя демонстрация; данные сохранены."
        if report.reused
        else "Демонстрация подготовлена."
    )
    print(f"Task: {report.chat.task_id}")
    print(
        f"Draft V={report.draft.version} digest={sha256((report.draft.canonical_json or '').encode()).hexdigest()}"
    )
    print(f"HEAD={report.status.observed_head}")
    print(f"Published V={report.status.published_draft_version} H={report.status.published_head}")
    print(f"Вид: {VIEW_NAME}")
    if report.draft.model is not None and report.draft.model.analysis is not None:
        print(
            f"Imported analysis: {report.draft.model.analysis.run_id} cycle={report.draft.model.analysis.cycle}"
        )
        source_versions: dict[UUID, str] = {
            pin.version_id: pin.sha256 for pin in report.draft.model.analysis.sources
        }
        version_id: UUID
        for version_id in sorted(source_versions, key=str):
            print(
                f"BRD: /api/document-versions/{version_id}/content sha256={source_versions[version_id]}"
            )
    print(
        "Откройте чат, выберите «Предложить изменение», R-01 и именованный вид; подтвердите редакцию основания."
    )
    print("Запрос: Кому поручить дневную загрузку продаж? Покажи основание и альтернативу.")


async def run(api: str | None, frontend_url: str, time_limit: float) -> None:
    if api is not None:
        async with httpx.AsyncClient(base_url=api, timeout=120, trust_env=False) as client:
            print_report(await prepare(client, time_limit=time_limit), frontend_url)
        return
    app: FastAPI = create_app()
    container: object = app.state.dishka_container
    if not isinstance(container, AsyncContainer):
        raise RuntimeError("Application dependency container is unavailable")
    lifespan_started: bool = False
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://design-demo",
            timeout=120,
        ) as client:
            existing: DemoReport | None = await existing_demo(client)
            if existing is not None:
                print_report(existing, frontend_url)
                return
            lifespan_started = True
            async with app.router.lifespan_context(app):
                workspace: WorkspacePublicationService = await container.get(
                    WorkspacePublicationService
                )
                print_report(await prepare(client, workspace, time_limit=time_limit), frontend_url)
    finally:
        if not lifespan_started:
            await container.close()


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("prepare",))
    parser.add_argument("--frontend-url", default="http://localhost:3000")
    parser.add_argument("--api", help="Existing local API; its task must already be initialized")
    parser.add_argument("--timeout", type=float, default=180)
    options: DemoArguments = parser.parse_args(namespace=DemoArguments())
    if options.api is not None and urlsplit(options.api).hostname not in {
        "localhost",
        "127.0.0.1",
    }:
        parser.error("--api must identify the local isolated application")
    asyncio.run(
        run(options.api, options.frontend_url, options.timeout),
        loop_factory=asyncio.SelectorEventLoop,
    )


if __name__ == "__main__":
    main()
