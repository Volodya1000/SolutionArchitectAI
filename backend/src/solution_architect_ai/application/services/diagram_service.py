from hashlib import sha256
from uuid import UUID, uuid4

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.architecture_reads import (
    read_authorized_revision,
    read_draft,
)
from solution_architect_ai.application.internal.architecture.data_discussion import data_discussion
from solution_architect_ai.application.internal.architecture.data_projection import (
    data_html,
    model_data,
)
from solution_architect_ai.application.internal.architecture.model_workspace import (
    view_objects,
    view_references,
)
from solution_architect_ai.application.internal.context.actor_context import ensure_can_write
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.architecture_dto import DraftView
from solution_architect_ai.application.models.inbound.data_models import (
    ModelData,
    ModelDataDiscussion,
)
from solution_architect_ai.application.models.inbound.diagram_models import (
    DiagramChoice,
    DiagramCommand,
    DiagramSelection,
    DiagramSource,
    DiagramView,
    DiagramViewChoice,
    DiagramViews,
    DraftDiagramSource,
    GitDiagramSource,
    ModelView,
    PlantUMLProjection,
)
from solution_architect_ai.application.models.inbound.discussion_models import ModelDataSubject
from solution_architect_ai.application.models.outbound.diagram_models import (
    DiagramArtifact,
    DiagramSourceIdentity,
    GeneratedDiagram,
)
from solution_architect_ai.application.models.outbound.git_models import Revision
from solution_architect_ai.application.protocols.outbound.architecture_protocols import (
    ArchitectureCodec,
    ArchitectureRepository,
)
from solution_architect_ai.application.protocols.outbound.diagram_protocols import (
    DiagramGenerator,
    DiagramStore,
)
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel, View
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.architecture.validation import validate_model


class DiagramService:
    def __init__(
        self,
        task: ArchitectureTaskContext,
        codec: ArchitectureCodec,
        repository: ArchitectureRepository,
        diagram_store_context: StoreContext[DiagramStore],
        diagram_generator: DiagramGenerator,
    ) -> None:
        self._task: ArchitectureTaskContext = task
        self._codec: ArchitectureCodec = codec
        self._repository: ArchitectureRepository = repository
        self.diagram_store_context: StoreContext[DiagramStore] = diagram_store_context
        self.diagram_generator: DiagramGenerator = diagram_generator
        self.task_id: UUID = task.binding.task_id

    async def choices(self) -> tuple[DiagramChoice, ...]:
        store: DiagramStore
        async with self.diagram_store_context.open() as store:
            choices: tuple[DiagramChoice, ...] = await store.choices()
        base_sha: str | None = self._task.binding.base_main_sha
        if base_sha is None:
            return choices
        source: GitDiagramSource = GitDiagramSource(sha=base_sha)
        if any(choice.source == source for choice in choices):
            return choices
        try:
            # Read only the base explicitly authorized by the existing Git protocol.
            # A task-scoped model from another task is still not a diagram source.
            await self._snapshot(source)
        except (ArchitectureFailure, Missing):
            # The optional Git base must not hide usable PostgreSQL draft pins.
            # A direct request for the same pin still reports its precise failure.
            return choices
        return (*choices, DiagramChoice(source=source, label=f"Базовая редакция main · {base_sha}"))

    async def _snapshot(self, source: DiagramSource) -> tuple[ArchitectureModel, str, str]:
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

    async def data(self, source: DiagramSource) -> ModelData:
        model: ArchitectureModel
        digest: str
        label: str
        model, digest, label = await self._snapshot(source)
        return model_data(model, source, self.task_id, digest, label)

    async def discussion(self, subject: ModelDataSubject) -> ModelDataDiscussion:
        model: ArchitectureModel
        digest: str
        label: str
        model, digest, label = await self._snapshot(subject.source)
        data: ModelData = model_data(model, subject.source, self.task_id, digest, label)
        view: View | None = next((item for item in model.views if item.id == subject.view_id), None)
        if view is None:
            raise Missing("model_data_view")
        return data_discussion(
            data, subject, tuple(pin for pin in model.sources if isinstance(pin, SourcePin)), view
        )

    async def export_data(self, source: DiagramSource) -> str:
        return data_html(await self.data(source))

    async def views(self, source: DiagramSource) -> DiagramViews:
        model: ArchitectureModel
        model, _, _ = await self._snapshot(source)
        return DiagramViews(
            views=tuple(DiagramViewChoice(id=v.id, name=v.name) for v in model.views)
        )

    async def create(self, chat_id: UUID, command: DiagramCommand) -> DiagramView:
        ensure_can_write(self._task.actor)
        store: DiagramStore
        async with self.diagram_store_context.open() as store:
            replay: DiagramView | None = await store.replay(chat_id, command)
        if replay is not None:
            await self._snapshot(replay.source)
            return replay
        model: ArchitectureModel
        digest: str
        label: str
        model, digest, label = await self._snapshot(command.source)
        source_identity: DiagramSourceIdentity = DiagramSourceIdentity(
            self.task_id, command.source, label, digest
        )
        generated: GeneratedDiagram = await self.diagram_generator.generate(
            model, command.view_id, source_identity, command.profile
        )
        async with self.diagram_store_context.open() as store:
            return await store.save(chat_id, command, uuid4(), source_identity, generated)

    async def read_view(self, selection: DiagramSelection) -> ModelView:
        model: ArchitectureModel
        digest: str
        label: str
        model, digest, label = await self._snapshot(selection.source)
        identity: DiagramSourceIdentity = DiagramSourceIdentity(
            self.task_id, selection.source, label, digest
        )
        generated: GeneratedDiagram = await self.diagram_generator.generate(
            model, selection.view_id, identity, selection.profile
        )
        return ModelView(
            source=selection.source,
            revision_label=label,
            model_digest=digest,
            projection=PlantUMLProjection(
                **generated.manifest.model_dump(),
                puml=generated.source_document.data.decode("utf-8"),
            ),
            svg=generated.preview.data.decode("utf-8"),
            svg_digest=generated.preview.digest,
            objects=view_objects(model, selection.view_id),
            references=view_references(model, selection.view_id),
        )

    async def messages(self, chat_id: UUID) -> tuple[UUID, ...]:
        store: DiagramStore
        async with self.diagram_store_context.open() as store:
            return await store.list_messages(chat_id)

    async def get(self, message_id: UUID) -> tuple[DiagramView, bytes]:
        store: DiagramStore
        async with self.diagram_store_context.open() as store:
            result: DiagramView
            preview: DiagramArtifact
            result, preview = await store.get(message_id)
        digest: str
        _, digest, _ = await self._snapshot(result.source)
        if result.model_digest != digest or preview.digest != result.svg_digest:
            raise ArchitectureFailure(
                "diagram_digest_mismatch", "Сохранённая проекция не соответствует снимку"
            )
        return result, preview.data
