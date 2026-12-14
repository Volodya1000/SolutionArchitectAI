import re
from dataclasses import dataclass
from hashlib import sha256
from typing import Final, Literal
from uuid import UUID

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.application.models.inbound.check_models import CheckJournal
from solution_architect_ai.application.models.inbound.data_models import ModelData
from solution_architect_ai.application.models.inbound.export_models import (
    ExportFile,
    ExportPin,
    ExportPreview,
)
from solution_architect_ai.application.models.inbound.interaction_models import ModelInteractions
from solution_architect_ai.application.models.outbound.diagram_models import DiagramSourceIdentity
from solution_architect_ai.domain.architecture.model import ArchitectureModel, View

type Projection = Literal["data", "interactions"]
STATUS: Final[str] = "Черновик. Не согласовано"
TITLES: Final[dict[ExportFile, str]] = {
    ExportFile.REQUIREMENTS: "Требования и уточнения",
    ExportFile.DATA: "Каталог данных и матрица потоков",
    ExportFile.FLOWS: "Потоки данных",
    ExportFile.SYSTEMS: "Системы и матрица взаимодействий",
    ExportFile.CALLS: "Межсистемные вызовы",
    ExportFile.MODEL: "Структурированная модель",
    ExportFile.REPORT: "Решения, проверки и риски",
}
# Canonical bytes cannot be redacted without changing the model identity.
_PRIVATE: Final[re.Pattern[str]] = re.compile(
    r'(?i)(?:(?:\b|__)(?:api[_-]?key|password|authorization|access_token|private_key)\b["\s]*(?:[:=]|,\s*"value")|'
    r"\b(?:sk-[\w-]{20,}|AIza[\w-]{30,}|gh[pousr]_[\w]{30,})|-----BEGIN [A-Z ]*PRIVATE KEY|"
    r'(?<!\w)\.env\b|\bBearer\s+[a-z\d._-]{10,}|"(?:path|original_name)"\s*:\s*"(?:/|\.\.[/\\]|\\\\)|(?:^|[\s"])(?:/(?:home|tmp|var|etc|app|workspace|root|opt)/|[a-z]:\\\\))'
)


def ensure_safe_content(content: str) -> None:
    if _PRIVATE.search(content):
        raise ArchitectureFailure(
            "export_sensitive", "Обнаружены признаки секрета или внутреннего пути"
        )


@dataclass(frozen=True)
class ExportSnapshot:
    pin: ExportPin
    identity: DiagramSourceIdentity
    model: ArchitectureModel
    canonical: bytes
    journal: CheckJournal
    data: ModelData
    systems: ModelInteractions

    def view(self, projection: Projection) -> View | None:
        rows: set[UUID] = (
            {flow.id for flow in self.data.flows}
            if projection == "data"
            else {call.id for call in self.systems.interactions}
        )
        return next(
            (
                view
                for view in self.model.views
                if rows and rows <= {edge.relationship_id for edge in view.edges}
            ),
            None,
        )

    def preview(self) -> ExportPreview:
        available: list[ExportFile] = [
            ExportFile.REQUIREMENTS,
            ExportFile.DATA,
            ExportFile.SYSTEMS,
            ExportFile.MODEL,
            ExportFile.REPORT,
        ]
        if self.view("data"):
            available.extend((ExportFile.FLOWS, ExportFile.FLOW_SOURCE))
        if self.view("interactions"):
            available.extend((ExportFile.CALLS, ExportFile.CALL_SOURCE))
        if len(available) == len(ExportFile) - 1:
            available.append(ExportFile.ARCHIVE)
        return ExportPreview(
            pin=self.pin,
            available=tuple(available),
            questions=tuple(q.text for q in self.model.analysis.questions if q.status == "open")
            if self.model.analysis
            else (),
            risks=self.journal.risks,
        )


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()
