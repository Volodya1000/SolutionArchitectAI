from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.internal.architecture.export.bundle import build_export
from solution_architect_ai.application.internal.architecture.export.snapshot import (
    ExportSnapshot,
    digest,
    ensure_safe_content,
)
from solution_architect_ai.application.internal.architecture.proposals.data_projection import (
    model_data,
)
from solution_architect_ai.application.internal.architecture.proposals.interaction_projection import (
    model_interactions,
)
from solution_architect_ai.application.internal.architecture.workspace.diagram_snapshot import (
    DiagramSnapshotReader,
)
from solution_architect_ai.application.models.inbound.check_models import CheckJournal
from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.export_models import (
    ExportFile,
    ExportPin,
    ExportPreview,
)
from solution_architect_ai.application.models.outbound.diagram_models import DiagramSourceIdentity
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.application.protocols.outbound.diagram_protocols import DiagramGenerator
from solution_architect_ai.application.services.check_service import CheckService
from solution_architect_ai.domain.architecture.model import ArchitectureModel


class ExportService:
    def __init__(
        self,
        reader: DiagramSnapshotReader,
        codec: ArchitectureCodec,
        checks: CheckService,
        generator: DiagramGenerator,
    ) -> None:
        self._reader: DiagramSnapshotReader = reader
        self._codec: ArchitectureCodec = codec
        self._checks: CheckService = checks
        self._generator: DiagramGenerator = generator

    async def _snapshot(self, draft: DraftDiagramSource) -> ExportSnapshot:
        model: ArchitectureModel
        model_digest: str
        label: str
        model, model_digest, label = await self._reader.read(draft)
        canonical: str = self._codec.encode(model)
        if digest(canonical.encode()) != draft.digest:
            raise ArchitectureFailure("diagram_digest_mismatch", "Канонический снимок не совпадает")
        ensure_safe_content(canonical)
        journal: CheckJournal = await self._checks.journal_for_export(model, draft)
        reports: str = journal.model_dump_json()
        ensure_safe_content(reports)
        pin: ExportPin = ExportPin(
            task_id=self._reader.task_id, draft=draft, journal_digest=digest(reports.encode())
        )
        return ExportSnapshot(
            pin,
            DiagramSourceIdentity(pin.task_id, draft, label, model_digest),
            model,
            canonical.encode(),
            journal,
            model_data(model, draft, pin.task_id, model_digest, label),
            model_interactions(model, draft, pin.task_id, model_digest, label),
        )

    async def preview(self, draft: DraftDiagramSource) -> ExportPreview:
        return (await self._snapshot(draft)).preview()

    async def download(self, pin: ExportPin, file: ExportFile) -> bytes:
        if pin.task_id != self._reader.task_id:
            raise Missing("task")
        snapshot: ExportSnapshot = await self._snapshot(pin.draft)
        if snapshot.pin != pin:
            raise ArchitectureFailure(
                "export_changed", "Журнал проверок изменился. Обновите состав."
            )
        return await build_export(snapshot, self._generator, file)
