from typing import Final

import pytest

from backend.test_helpers.extraction_resources import ExtractionResources, upload
from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.models.inbound.document_dto import DocumentVersionView
from solution_architect_ai.application.models.inbound.extraction_models import ExtractionView
from solution_architect_ai.application.models.inbound.requirement_briefs import (
    BriefMismatch,
    ChooseBrief,
    RequirementBrief,
)
from solution_architect_ai.application.services.requirement_brief_service import (
    RequirementBriefService,
)
from solution_architect_ai.infrastructure.workers.extraction_worker import ExtractionWorker

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]


async def test_edit_and_reject_are_durable_without_overwriting_the_verified_source(
    resources: ExtractionResources,
) -> None:
    original: str = "Важно отметить, что система хранит данные 30 дней."
    version: DocumentVersionView = await upload(resources, original + "\n")
    run: ExtractionView = await resources.start([version.version_id])
    worker: ExtractionWorker = await resources.container.get(ExtractionWorker)
    await worker.execute(run.id)
    snapshot: ExtractionView = await resources.view(run.id)
    assert [item.original_text for item in snapshot.requirements] == [original]
    service: RequirementBriefService = await resources.container.get(RequirementBriefService)
    briefs: list[RequirementBrief] = await service.list_briefs(run.id)
    assert len(briefs) == 1
    initial: RequirementBrief = briefs[0]
    assert initial.requirement_id == snapshot.requirements[0].id
    assert initial.suggestion == "Система хранит данные 30 дней."
    assert initial.selected_text is None

    def choose(revision: int, text: str | None) -> ChooseBrief:
        return ChooseBrief(revision=revision, fingerprint=initial.fingerprint, text=text)

    declined: RequirementBrief | BriefMismatch = await service.choose(
        run.id, initial.requirement_id, choose(0, "Система хранит данные 60 дней.")
    )
    assert declined == BriefMismatch(reason="conditions_changed", terms=["30", "60"])
    assert await service.list_briefs(run.id) == briefs

    command: ChooseBrief = choose(0, "Срок хранения данных — 30 дней.")
    edited: RequirementBrief | BriefMismatch = await service.choose(
        run.id, initial.requirement_id, command
    )
    assert isinstance(edited, RequirementBrief)
    assert (edited.selected_text, edited.revision) == (command.text, 1)
    assert await service.list_briefs(run.id) == [edited]
    assert await service.choose(run.id, initial.requirement_id, command) == edited

    with pytest.raises(Conflict, match="stale_brief"):
        await service.choose(run.id, initial.requirement_id, choose(0, None))

    restored: RequirementBrief | BriefMismatch = await service.choose(
        run.id, initial.requirement_id, choose(1, None)
    )
    assert isinstance(restored, RequirementBrief)
    assert (restored.selected_text, restored.revision) == (None, 2)
    assert await service.list_briefs(run.id) == [restored]
    assert (await resources.view(run.id)).requirements == snapshot.requirements
    assert snapshot.requirements[0].sources[0].version_id == version.version_id
    assert snapshot.requirements[0].sources[0].quote == original
