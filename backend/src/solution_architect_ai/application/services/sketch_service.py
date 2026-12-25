from datetime import UTC, datetime
from hashlib import sha256
from uuid import UUID, uuid4

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.architecture.sketches.document_preview import (
    document_context,
)
from solution_architect_ai.application.internal.architecture.sketches.sketch_runtime import (
    SketchRuntime,
)
from solution_architect_ai.application.internal.architecture.sketches.sketch_sources import (
    sketch_source_fragments,
)
from solution_architect_ai.application.internal.architecture.sources.source_pin_service import (
    SourcePinService,
)
from solution_architect_ai.application.internal.architecture.workspace.diagram_snapshot import (
    DiagramSnapshotReader,
)
from solution_architect_ai.application.internal.context.actor_context import ensure_can_write
from solution_architect_ai.application.internal.context.architecture_task_context import (
    ArchitectureTaskContext,
)
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchGraph,
    SketchKind,
)
from solution_architect_ai.application.models.inbound.sketch_models import (
    DocumentSketch,
    SketchCommand,
    SketchView,
)
from solution_architect_ai.application.models.outbound.sketch_models import (
    GeneratedSketch,
    SketchGenerationContext,
)
from solution_architect_ai.application.protocols.inbound.document_protocols import DocumentReader
from solution_architect_ai.application.protocols.outbound.sketch_store_protocols import SketchStore
from solution_architect_ai.application.protocols.outbound.store_context_protocols import (
    StoreContext,
)
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.documents import ParsedDocument


class SketchService:
    def __init__(
        self,
        task: ArchitectureTaskContext,
        snapshots: DiagramSnapshotReader,
        sources: SourcePinService,
        context: StoreContext[SketchStore],
        runtime: SketchRuntime,
    ) -> None:
        self._task: ArchitectureTaskContext = task
        self._snapshots: DiagramSnapshotReader = snapshots
        self._sources: SourcePinService = sources
        self._context: StoreContext[SketchStore] = context
        self._runtime: SketchRuntime = runtime

    async def preview_document(
        self, version_id: UUID, kind: SketchKind, documents: DocumentReader
    ) -> DocumentSketch:
        ensure_can_write(self._task.actor)
        version: DocumentVersionView = await documents.get_version(version_id)
        if version.task_id != self._task.binding.task_id:
            raise ArchitectureFailure(
                "sketch_source_missing", "Документ не найден", status_code=404
            )
        parsed: ParsedDocument = await documents.get_parsed_document(version_id)
        context: SketchGenerationContext = document_context(
            version, parsed, self._task.binding.workspace_id
        )
        graph: SketchGraph
        generated: GeneratedSketch
        graph, generated = await self._generate(
            context,
            kind,
            "Покажи минимальную архитектуру по этому BRD. Включи только подтверждаемые связи. "
            "Перечисли неопределённости и предварительные допущения в примечаниях.",
            None,
        )
        return DocumentSketch(
            version_id=version_id,
            graph=graph,
            svg=generated.svg.decode("utf-8"),
            puml=generated.puml,
            warnings=parsed.warnings,
        )

    async def _generate(
        self,
        generation_context: SketchGenerationContext,
        kind: SketchKind,
        instruction: str,
        parent_graph: SketchGraph | None,
    ) -> tuple[SketchGraph, GeneratedSketch]:
        async with self._runtime.capacity.hold():
            try:
                graph: SketchGraph = await self._runtime.agent.generate_sketch(
                    generation_context,
                    kind,
                    instruction,
                    parent_graph,
                )
            except StructuredGenerationFailure as error:
                raise ArchitectureFailure(
                    f"sketch_{error.reason.value}",
                    "Не удалось получить проверенный эскиз. Повторите запрос.",
                    status_code=413
                    if error.reason == StructuredErrorCode.CONTEXT_TOO_LARGE
                    else 503,
                ) from None
            generated: GeneratedSketch = await self._runtime.renderer.render(graph)
        return graph, generated

    async def create(self, chat_id: UUID, command: SketchCommand) -> SketchView:
        ensure_can_write(self._task.actor)
        store: SketchStore
        async with self._context.open() as store:
            replay: SketchView | None = await store.replay(chat_id, command)
        if replay is not None:
            await self._verify(replay)
            return replay
        parent: SketchView | None = await self._parent(chat_id, command)
        model: ArchitectureModel
        digest: str
        label: str
        model, digest, label = await self._snapshots.read(command.source)
        if parent is not None and parent.model_digest != digest:
            raise ArchitectureFailure(
                "sketch_digest_mismatch", "Источник родительского эскиза не совпадает"
            )
        generation_context: SketchGenerationContext = SketchGenerationContext(
            task_id=self._task.binding.task_id,
            source=command.source,
            revision_label=label,
            model_digest=digest,
            model=model,
            source_fragments=await sketch_source_fragments(model, self._task.scope, self._sources),
        )
        graph: SketchGraph
        generated: GeneratedSketch
        graph, generated = await self._generate(
            generation_context,
            command.kind,
            command.instruction,
            None if parent is None else parent.graph,
        )
        sketch_id: UUID = uuid4()
        result: SketchView = SketchView(
            sketch_id=sketch_id,
            message_id=sketch_id,
            task_id=self._task.binding.task_id,
            chat_id=chat_id,
            parent_sketch_id=command.parent_sketch_id,
            version=1 if parent is None else parent.version + 1,
            source=command.source,
            revision_label=label,
            model_digest=digest,
            kind=command.kind,
            instruction=command.instruction,
            graph=graph,
            puml=generated.puml,
            svg_digest=sha256(generated.svg).hexdigest(),
            created_at=datetime.now(UTC),
        )
        async with self._context.open() as store:
            return await store.save(command, result, generated.svg)

    async def _parent(self, chat_id: UUID, command: SketchCommand) -> SketchView | None:
        if command.parent_sketch_id is None:
            return None
        store: SketchStore
        async with self._context.open() as store:
            parent: SketchView
            parent, _ = await store.get(command.parent_sketch_id)
        if (parent.chat_id, parent.source, parent.kind) != (chat_id, command.source, command.kind):
            raise ArchitectureFailure(
                "sketch_parent_mismatch", "Правка должна сохранять чат, источник и тип эскиза"
            )
        return parent

    async def _verify(self, result: SketchView) -> None:
        model: ArchitectureModel
        digest: str
        model, digest, _ = await self._snapshots.read(result.source)
        if digest != result.model_digest or result.task_id != self._task.binding.task_id:
            raise ArchitectureFailure("sketch_digest_mismatch", "Источник эскиза не совпадает")
        await sketch_source_fragments(model, self._task.scope, self._sources)

    async def get(self, sketch_id: UUID) -> tuple[SketchView, bytes]:
        store: SketchStore
        async with self._context.open() as store:
            result: SketchView
            svg: bytes
            result, svg = await store.get(sketch_id)
        await self._verify(result)
        if sha256(svg).hexdigest() != result.svg_digest:
            raise ArchitectureFailure("sketch_digest_mismatch", "Сохранённый SVG повреждён")
        return result, svg

    async def history(self, chat_id: UUID) -> tuple[SketchView, ...]:
        store: SketchStore
        async with self._context.open() as store:
            results: tuple[SketchView, ...] = await store.history(chat_id)
        result: SketchView
        verified: set[tuple[str, str]] = set()
        for result in results:
            source_key: tuple[str, str] = (result.source.model_dump_json(), result.model_digest)
            if source_key in verified:
                continue
            await self._verify(result)
            verified.add(source_key)
        return results
