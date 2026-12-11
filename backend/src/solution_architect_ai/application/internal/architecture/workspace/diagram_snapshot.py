from hashlib import sha256
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.workspace.architecture_reads import (
    read_authorized_revision,
    read_draft,
)
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramSource,
    DraftDiagramSource,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureRepository,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validation import validate_model


class DiagramSnapshotReader:
    def __init__(
        self,
        task: ArchitectureTaskContext,
        codec: ArchitectureCodec,
        repository: ArchitectureRepository,
    ) -> None:
        self._task: ArchitectureTaskContext = task
        self._codec: ArchitectureCodec = codec
        self._repository: ArchitectureRepository = repository
        self.task_id: UUID = task.binding.task_id

    async def read(self, source: DiagramSource) -> tuple[ArchitectureModel, str, str]:
        model: ArchitectureModel
        digest: str
        label: str
        if isinstance(source, DraftDiagramSource):
            model, digest, label = await self._draft_snapshot(source)
        else:
            revision: Revision = await read_authorized_revision(
                self._task, self._repository, source.sha
            )
            model = revision.model
            digest = revision.model_digest
            label = f"Публикация · {source.sha}"
        if model.workspace_id != self._task.binding.workspace_id or (
            model.scope is not None and model.scope.task_id != self.task_id
        ):
            raise ArchitectureFailure(
                "diagram_scope_mismatch", "Снимок относится к другой задаче", status_code=404
            )
        if not validate_model(model).valid:
            raise ArchitectureFailure("diagram_invalid_model", "Снимок структурно некорректен")
        return model, digest, label

    async def _draft_snapshot(
        self, source: DraftDiagramSource
    ) -> tuple[ArchitectureModel, str, str]:
        draft: DraftView = await read_draft(
            self._task.store_context, self._codec, self.task_id, source.version
        )
        if not draft.validation.valid or draft.model is None or draft.canonical_json is None:
            raise ArchitectureFailure(
                "diagram_invalid_model", "Сохранённый снимок структурно некорректен"
            )
        digest: str = sha256(draft.canonical_json.encode()).hexdigest()
        if digest != source.digest:
            raise ArchitectureFailure(
                "diagram_digest_mismatch", "Digest сохранённого черновика не совпадает"
            )
        return draft.model, digest, f"Черновик №{source.version} · {digest[:12]}"
