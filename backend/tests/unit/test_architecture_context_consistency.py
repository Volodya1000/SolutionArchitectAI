from collections.abc import Awaitable
from dataclasses import replace
from typing import Final
from unittest.mock import Mock
from uuid import UUID

import pytest

from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.analysis_models import ImportAnalysis
from solution_architect_ai.application.models.inbound.architecture_dto import (
    DraftView,
    EditDraft,
    ImportDraft,
    RenameObjectCommand,
)
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    AcceptDraftBase,
)
from solution_architect_ai.application.models.inbound.task_models import TaskBinding, TaskGitState
from solution_architect_ai.application.models.outbound.task_models import RepositoryScope
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
    ArchitectureStore,
    RepositoryLock,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.architecture_analysis_service import (
    ArchitectureAnalysisService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.application.services.draft_base_service import DraftBaseService
from solution_architect_ai.persistence.architecture.codec import JsonArchitectureCodec

BINDING: Final[TaskBinding] = TaskBinding(
    UUID(int=1),
    UUID(int=2),
    UUID(int=3),
    UUID(int=4),
    f"refs/heads/task/{UUID(int=1)}",
    "a" * 40,
    "b" * 40,
    TaskGitState.READY,
)


def test_task_context_rejects_actor_from_another_task() -> None:
    context: StoreContext[ArchitectureStore] = Mock(spec=StoreContext)

    with pytest.raises(ValueError, match="share a task context"):
        ArchitectureTaskContext(BINDING, ActorContext.local(UUID(int=99)), context)


@pytest.mark.anyio
async def test_reader_cannot_accept_draft_base_through_bound_service() -> None:
    actor: ActorContext = replace(ActorContext.local(BINDING.task_id), can_write=False)
    context: StoreContext[ArchitectureStore] = Mock(spec=StoreContext)
    service: DraftBaseService = DraftBaseService(
        ArchitectureTaskContext(BINDING, actor, context),
        JsonArchitectureCodec(),
        Mock(spec=ArchitectureRepository),
        Mock(spec=RepositoryLock),
    )
    command: AcceptDraftBase = AcceptDraftBase(
        operation_id=UUID(int=6),
        expected_version=1,
        old_base=None,
        new_head="a" * 40,
        reviewed_diff_digest="reviewed-diff",
    )

    with pytest.raises(PermissionDenied, match="architecture_write_denied"):
        await service.accept(command)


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
