import json
import re
from io import BytesIO
from typing import Final
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.internal.architecture.export.catalogs import (
    data_page,
    systems_page,
)
from solution_architect_ai.application.internal.architecture.export.pages import index_page
from solution_architect_ai.application.internal.architecture.export.register import register_page
from solution_architect_ai.application.internal.architecture.export.report import report_page
from solution_architect_ai.application.internal.architecture.export.snapshot import (
    STATUS,
    ExportSnapshot,
    Projection,
    digest,
)
from solution_architect_ai.application.internal.architecture.workspace.model_workspace import (
    projected_model,
)
from solution_architect_ai.application.models.inbound.diagram_models import ModelSelection
from solution_architect_ai.application.models.inbound.export_models import ExportFile
from solution_architect_ai.application.models.outbound.diagram_models import GeneratedDiagram
from solution_architect_ai.application.protocols.outbound.diagram_protocols import DiagramGenerator
from solution_architect_ai.domain.architecture.model import (
    AnalysisSnapshot,
    ArchitectureModel,
    View,
)

_DIAGRAMS: Final[dict[ExportFile, tuple[ExportFile, Projection]]] = {
    ExportFile.FLOWS: (ExportFile.FLOW_SOURCE, "data"),
    ExportFile.CALLS: (ExportFile.CALL_SOURCE, "interactions"),
}


def _manifest(
    snapshot: ExportSnapshot, files: dict[str, bytes], diagrams: dict[ExportFile, GeneratedDiagram]
) -> bytes:
    model: ArchitectureModel = snapshot.model
    analysis: AnalysisSnapshot | None = model.analysis
    return json.dumps(
        {
            "format": "saa-draft/1",
            "status": STATUS,
            **snapshot.pin.model_dump(mode="json"),
            "formats": {
                "html": "HTML5",
                "json": "saa-runtime/1.1",
                "svg": "SVG 1.1",
                "puml": "light-v1",
            },
            "analysis": {
                "run_id": analysis.run_id,
                "cycle": analysis.cycle,
                "resume_version": analysis.resume_version,
                "digest": analysis.digest,
                "history_id": analysis.history_id,
            }
            if analysis
            else None,
            "sources": [
                {
                    "id": s.id,
                    "document_id": s.document_id,
                    "version_id": s.version_id,
                    "sha256": s.sha256,
                }
                for s in model.sources
            ],
            "decisions": [{"id": d.id, "revision": d.revision} for d in model.decisions],
            "reports": [
                {
                    "operation_id": r.command.operation_id,
                    "draft": r.command.draft.model_dump(),
                    "validator": r.validator,
                    "sha256": digest(r.model_dump_json().encode()),
                    "current": r.command.operation_id in snapshot.journal.current_ids,
                }
                for r in snapshot.journal.history
            ],
            "diagrams": {
                file.stem: diagram.manifest.model_dump(mode="json")
                for file, diagram in diagrams.items()
            },
            "files": [
                {
                    "path": name,
                    "artifact": name.split(".")[0] if name.startswith("A-") else None,
                    "sha256": digest(content),
                }
                for name, content in files.items()
            ],
        },
        default=str,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
    ).encode()


def _archive(
    snapshot: ExportSnapshot, files: dict[str, bytes], diagrams: dict[ExportFile, GeneratedDiagram]
) -> bytes:
    files["index.html"] = index_page(snapshot, diagrams)
    if set(files) != {
        "index.html",
        *(f.value for f in ExportFile if f != ExportFile.ARCHIVE),
    } or not all(files.values()):
        raise ArchitectureFailure("export_incomplete", "Не удалось собрать все файлы")
    files["manifest.json"] = _manifest(snapshot, files, diagrams)
    buffer: BytesIO = BytesIO()
    with ZipFile(buffer, "w") as archive:
        for name, content in files.items():
            archive.writestr(ZipInfo(name), content, compress_type=ZIP_DEFLATED)
    return buffer.getvalue()


async def _diagram(
    snapshot: ExportSnapshot, generator: DiagramGenerator, projection: Projection
) -> GeneratedDiagram:
    view: View | None = snapshot.view(projection)
    if view is None:
        raise ArchitectureFailure("export_incomplete", "Нет полного вида для проекции")
    selection: ModelSelection = ModelSelection(
        source=snapshot.pin.draft, view_id=view.id, projection=projection
    )
    diagram: GeneratedDiagram = await generator.generate(
        projected_model(snapshot.model, selection), view.id, snapshot.identity, selection.profile
    )
    # Test visible labels, never incidental matches inside IDs, colors or the digest.
    markers: set[str] = {
        marker.decode() for marker in re.findall(rb">([NE][0-9]+):", diagram.preview.data)
    }
    if (
        not diagram.manifest.edges
        or not diagram.source_document.data
        or any(
            item.marker not in markers
            for item in (*diagram.manifest.nodes, *diagram.manifest.edges)
        )
    ):
        raise ArchitectureFailure("diagram_renderer_invalid", "Схема без связей", status_code=503)
    return diagram


async def build_export(
    snapshot: ExportSnapshot, generator: DiagramGenerator, requested: ExportFile
) -> bytes:
    if requested not in snapshot.preview().available:
        raise ArchitectureFailure("export_incomplete", "Нет полных видов данных и вызовов")
    files: dict[str, bytes] = {}
    diagrams: dict[ExportFile, GeneratedDiagram] = {}
    if requested in (ExportFile.DATA, ExportFile.ARCHIVE):
        files[ExportFile.DATA] = data_page(snapshot.data)
    if requested in (ExportFile.SYSTEMS, ExportFile.ARCHIVE):
        files[ExportFile.SYSTEMS] = systems_page(snapshot.systems)
    for file, render in (
        (ExportFile.REQUIREMENTS, register_page),
        (ExportFile.REPORT, report_page),
    ):
        if requested in (ExportFile.ARCHIVE, file):
            files[file] = render(snapshot)
    if requested in (ExportFile.ARCHIVE, ExportFile.MODEL):
        files[ExportFile.MODEL] = snapshot.canonical
    for image, (source, projection) in _DIAGRAMS.items():
        if requested in (ExportFile.ARCHIVE, image, source):
            diagram: GeneratedDiagram = await _diagram(snapshot, generator, projection)
            diagrams[image] = diagram
            files[image] = diagram.preview.data
            files[source] = diagram.source_document.data
    return (
        _archive(snapshot, files, diagrams) if requested == ExportFile.ARCHIVE else files[requested]
    )
