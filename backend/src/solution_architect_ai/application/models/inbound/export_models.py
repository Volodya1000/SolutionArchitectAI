from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.diagram_models import DraftDiagramSource
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO


class ExportFile(StrEnum):
    ARCHIVE = "draft.zip"
    REQUIREMENTS = "A-01.html"
    DATA = "A-02.html"
    FLOWS = "A-03.svg"
    FLOW_SOURCE = "A-03.puml"
    SYSTEMS = "A-04.html"
    CALLS = "A-05.svg"
    CALL_SOURCE = "A-05.puml"
    MODEL = "A-06.json"
    REPORT = "A-07.html"

    @property
    def stem(self) -> str:
        return self.value.split(".", maxsplit=1)[0]

    @property
    def suffix(self) -> str:
        return self.value.split(".", maxsplit=1)[1]


class ExportPin(ImmutableDTO):
    task_id: UUID
    draft: DraftDiagramSource
    journal_digest: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]


class ExportPreview(ImmutableDTO):
    pin: ExportPin
    questions: tuple[str, ...]
    risks: tuple[str, ...]
    available: tuple[ExportFile, ...]
