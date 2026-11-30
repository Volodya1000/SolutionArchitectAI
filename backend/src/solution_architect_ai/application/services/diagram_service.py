from hashlib import sha256
from uuid import UUID, uuid4

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.diagram_projection import (
    project_diagram,
)
from solution_architect_ai.application.internal.context.actor_context import ensure_can_write
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.architecture_history_models import (
    RevisionView,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramCommand,
    DiagramProjection,
    DiagramSource,
    DiagramView,
    DiagramViewChoice,
    DiagramViews,
    DraftDiagramSource,
)
from solution_architect_ai.application.protocols.outbound.diagram_protocols import (
    DiagramRenderer,
    DiagramStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.application.services.architecture_history_service import (
    ArchitectureHistoryService,
)
from solution_architect_ai.application.services.architecture_service import ArchitectureService
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.validation import validate_model


class DiagramService:
    def __init__(
        self,
        drafts: ArchitectureService,
        history: ArchitectureHistoryService,
        stores: StoreContext[DiagramStore],
        renderer: DiagramRenderer,
    ) -> None:
        self.drafts: ArchitectureService = drafts
        self.history: ArchitectureHistoryService = history
        self.stores: StoreContext[DiagramStore] = stores
        self.renderer: DiagramRenderer = renderer
        self.task_id: UUID = drafts.actor.task_id

    async def choices(self) -> tuple[DiagramChoice, ...]:
        store: DiagramStore
        async with self.stores.open() as store:
            return await store.choices(self.task_id)

    async def _snapshot(self, source: DiagramSource) -> tuple[ArchitectureModel, str, str]:
        model: ArchitectureModel
        digest: str
        label: str
        if isinstance(source, DraftDiagramSource):
            model, digest, label = await self._draft_snapshot(source)
        else:
            revision: RevisionView = await self.history.read_revision(source.sha)
            model = revision.model
            digest = revision.revision.model_digest
            label = f"Публикация · {source.sha}"
        if model.workspace_id != self.drafts.workspace_id or (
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
        draft: DraftView = await self.drafts.get(source.version)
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

    async def views(self, source: DiagramSource) -> DiagramViews:
        model: ArchitectureModel
        model, _, _ = await self._snapshot(source)
        return DiagramViews(
            views=tuple(DiagramViewChoice(id=v.id, name=v.name) for v in model.views)
        )

    async def create(self, chat_id: UUID, command: DiagramCommand) -> DiagramView:
        ensure_can_write(self.drafts.actor)
        store: DiagramStore
        async with self.stores.open() as store:
            replay: DiagramView | None = await store.replay(self.task_id, chat_id, command)
        if replay is not None:
            await self._snapshot(replay.source)
            return replay
        model: ArchitectureModel
        digest: str
        label: str
        model, digest, label = await self._snapshot(command.source)
        projection: DiagramProjection = project_diagram(model, command.view_id, command.profile)
        # Pin the source identity in both artifacts without including user supplied code.
        projection = projection.model_copy(
            update={
                "puml": projection.puml.replace(
                    "@startuml\n",
                    f"@startuml\n' task={self.task_id} view={command.view_id} model_digest={digest}\n' {label}\n",
                    1,
                )
            }
        )
        if len(projection.puml.encode()) > 100_000:
            raise ArchitectureFailure(
                "diagram_too_large", "Исходник превышает 100 КБ", status_code=413
            )
        provenance: str = f"task={self.task_id}; view={command.view_id}; profile={command.profile}; model_digest={digest}; revision={label}"
        svg: str = await self.renderer.render(projection.puml, provenance=provenance)
        result: DiagramView = DiagramView(
            message_id=uuid4(),
            task_id=self.task_id,
            source=command.source,
            revision_label=label,
            model_digest=digest,
            projection=projection,
            svg_digest=sha256(svg.encode()).hexdigest(),
        )
        async with self.stores.open() as store:
            return await store.save(chat_id, command, result, svg)

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        store: DiagramStore
        async with self.stores.open() as store:
            return await store.list_messages(self.task_id, chat_id)

    async def get(self, message_id: UUID) -> tuple[DiagramView, str]:
        store: DiagramStore
        async with self.stores.open() as store:
            result: DiagramView
            svg: str
            result, svg = await store.get(self.task_id, message_id)
        digest: str
        _, digest, _ = await self._snapshot(result.source)
        if result.model_digest != digest or sha256(svg.encode()).hexdigest() != result.svg_digest:
            raise ArchitectureFailure(
                "diagram_digest_mismatch", "Сохранённая проекция не соответствует снимку"
            )
        return result, svg
