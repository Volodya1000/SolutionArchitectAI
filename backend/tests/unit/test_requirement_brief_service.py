from unittest.mock import AsyncMock, MagicMock
from uuid import UUID, uuid4

import pytest

from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.workflows.review_generation import ReviewGeneration
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.requirement_briefs import (
    BriefMismatch,
    ChooseBrief,
    ProposedBrief,
    RequirementBrief,
)
from solution_architect_ai.application.protocols.outbound.brief_protocols import (
    RequirementBriefStore,
)
from solution_architect_ai.application.services.requirement_brief_service import (
    RequirementBriefService,
)
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


def service_for(original: str, proposed: str) -> RequirementBriefService:
    source: SourceRef = SourceRef(
        file_id=uuid4(),
        version_id=uuid4(),
        sha256="f" * 64,
        fragment_id="fragment-3",
        quote=original,
        status=EvidenceStatus.VERIFIED,
        locator=None,
        reason=None,
    )
    item: RequirementView = RequirementView(
        id=uuid4(),
        category=RequirementCategory.FUNCTIONAL,
        original_text=original,
        normalized_text=original,
        sources=[source],
    )
    store: AsyncMock = AsyncMock(spec=RequirementBriefStore)
    store.requirements.return_value = [item]
    store.choices.return_value = {}
    stores: MagicMock = MagicMock()
    stores.open.return_value.__aenter__.return_value = store
    generation: MagicMock = MagicMock(spec=ReviewGeneration)
    generation.generate.return_value = ProposedBrief(text=proposed)
    return RequirementBriefService(stores, ActorContext.local(uuid4()), generation)


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("original", "proposed"),
    [
        ("Диспетчер видит время отправления и время прибытия.", "Диспетчер видит время отмены."),
        ("Новое нажатие запускает весь процесс заново.", "Нажатие запускает шаг заново."),
        ("Система хранит данные 30 дней.", "30 дней."),
        ("Пользователь выбирает файл для отправки.", "Отправить чек."),
        ("Диспетчер составляет 5 отчётов.", "Диспетчер — 5 отчётов."),
        ("Важно отметить, что удалять нельзя, хранить.", "Удалять, нельзя хранить."),
    ],
)
async def test_model_cannot_substitute_or_omit_the_object_of_an_action(
    original: str, proposed: str
) -> None:
    service: RequirementBriefService = service_for(original, proposed)
    run: UUID = uuid4()
    brief: RequirementBrief = (await service.list_briefs(run))[0]
    result: ProposedBrief | BriefMismatch = await service.suggest(run, brief.requirement_id, brief)
    assert isinstance(result, BriefMismatch)
    assert result.reason == "conditions_changed"
    assert result.terms


@pytest.mark.anyio
async def test_model_can_shorten_a_numeric_predicate_without_a_local_suggestion() -> None:
    proposal: ProposedBrief = ProposedBrief(text="Срок обработки заявки — 5 рабочих дней.")
    service: RequirementBriefService = service_for(
        "Срок обработки заявки составляет 5 рабочих дней.", proposal.text
    )
    run: UUID = uuid4()
    brief: RequirementBrief = (await service.list_briefs(run))[0]
    assert await service.suggest(run, brief.requirement_id, brief) == proposal


@pytest.mark.anyio
async def test_consistent_model_suggestion_and_deliberate_manual_rewording_are_available() -> None:
    original: str = "R-14. Следует отметить, что система хранит данные 30 рабочих дней."
    proposed: str = "Система хранит данные 30 рабочих дней."
    service: RequirementBriefService = service_for(original, proposed)
    run: UUID = uuid4()
    brief: RequirementBrief = (await service.list_briefs(run))[0]
    assert await service.suggest(run, brief.requirement_id, brief) == ProposedBrief(text=proposed)
    manual: str = "Срок хранения данных — 30 рабочих дней."
    command: ChooseBrief = ChooseBrief(text=manual, fingerprint=brief.fingerprint, revision=0)
    chosen: RequirementBrief | BriefMismatch = await service.choose(
        run, brief.requirement_id, command
    )
    assert isinstance(chosen, RequirementBrief)
    assert chosen.selected_text == manual
