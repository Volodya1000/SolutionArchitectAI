from collections.abc import Awaitable
from dataclasses import replace
from typing import Final
from unittest.mock import Mock
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.publication_runtime import (
    PublicationRuntime,
)
from solution_architect_ai.application.internal.architecture.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    EditDraft,
    ImportDraft,
    RenameObjectCommand,
)
from solution_architect_ai.application.models.inbound.clarification_models import ActorContext
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.publication_events import (
    PublicationObserver,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.architecture_publication_service import (
    ArchitecturePublicationService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.draft_base_service import DraftBaseService
from solution_architect_ai.infrastructure.concurrency.publication_runner import (
    AsyncioPublicationRunner,
)
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

BINDING: Final[TaskBinding] = TaskBinding(
    UUID(int=1), UUID(int=2), UUID(int=3), UUID(int=4), None, None, None, TaskGitState.READY
)


@pytest.mark.parametrize("mismatch", ["task", "workspace"])
def test_history_rejects_draft_service_from_another_context(mismatch: str) -> None:
    context: StoreContext[ArchitectureStore] = Mock(spec=StoreContext)
    drafts: ArchitectureService = ArchitectureService(
        context,
        JsonArchitectureCodec(),
        ActorContext.local(UUID(int=99) if mismatch == "task" else BINDING.task_id),
        UUID(int=99) if mismatch == "workspace" else BINDING.workspace_id,
    )
    with pytest.raises(ValueError, match="context"):
        ArchitectureHistoryService(
            context, BINDING, Mock(spec=ArchitectureRepository), drafts, Mock(spec=SourcePinService)
        )


@pytest.mark.parametrize(
    "mismatch", ["draft_task", "history_task", "history_repository", "draft_workspace"]
)
def test_base_rejects_services_from_incompatible_contexts(mismatch: str) -> None:
    context: StoreContext[ArchitectureStore] = Mock(spec=StoreContext)
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    sources: SourcePinService = Mock(spec=SourcePinService)
    repository: ArchitectureRepository = Mock(spec=ArchitectureRepository)
    actor: ActorContext = ActorContext.local(BINDING.task_id)
    drafts: ArchitectureService = ArchitectureService(context, codec, actor, BINDING.workspace_id)
    history_binding: TaskBinding = replace(
        BINDING,
        task_id=UUID(int=99) if mismatch == "history_task" else BINDING.task_id,
        repository_id=UUID(int=99) if mismatch == "history_repository" else BINDING.repository_id,
    )
    history_drafts: ArchitectureService = ArchitectureService(
        context, codec, ActorContext.local(history_binding.task_id), history_binding.workspace_id
    )
    history: ArchitectureHistoryService = ArchitectureHistoryService(
        context, history_binding, repository, history_drafts, sources
    )
    publication: ArchitecturePublicationService = ArchitecturePublicationService(
        context,
        codec,
        actor,
        BINDING,
        PublicationRuntime(
            repository,
            Mock(spec=RepositoryLock),
            sources,
            Mock(spec=PublicationObserver),
            AsyncioPublicationRunner(),
        ),
    )
    if mismatch == "draft_task":
        drafts = ArchitectureService(
            context, codec, ActorContext.local(UUID(int=99)), BINDING.workspace_id
        )
    if mismatch == "draft_workspace":
        drafts = ArchitectureService(context, codec, actor, UUID(int=99))
    with pytest.raises(ValueError, match="context"):
        DraftBaseService(publication, history, drafts)


@pytest.mark.anyio
@pytest.mark.parametrize("operation", ["import_draft", "edit", "import_analysis"])
async def test_read_only_actor_cannot_write_through_bound_services(operation: str) -> None:
    actor: ActorContext = replace(ActorContext.local(BINDING.task_id), can_write=False)
    context: StoreContext[ArchitectureStore] = Mock(spec=StoreContext)
    codec: JsonArchitectureCodec = JsonArchitectureCodec()
    drafts: ArchitectureService = ArchitectureService(context, codec, actor, BINDING.workspace_id)
    analysis: ArchitectureAnalysisService = ArchitectureAnalysisService(
        context,
        codec,
        actor,
        RepositoryScope(BINDING.workspace_id, BINDING.repository_id),
        Mock(spec=SourcePinService),
    )
    pending: Awaitable[DraftView]
    if operation == "import_draft":
        pending = drafts.import_draft(ImportDraft(expected_version=0, model_json="{}"))
    elif operation == "edit":
        pending = drafts.edit(
            EditDraft(
                expected_version=1,
                commands=[
                    RenameObjectCommand(kind="rename_object", object_id=UUID(int=7), name="Renamed")
                ],
            )
        )
    else:
        pending = analysis.import_analysis(
            ImportAnalysis(
                operation_id=UUID(int=5),
                expected_version=0,
                run_id=UUID(int=6),
                expected_cycle=0,
                expected_resume_version=0,
            )
        )
    with pytest.raises(PermissionDenied, match="architecture_write_denied"):
        await pending
