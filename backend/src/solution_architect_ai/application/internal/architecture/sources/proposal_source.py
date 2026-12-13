from typing import Final

from solution_architect_ai.application.models.inbound.proposal_models import ProposalSource
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.documents import LocatorKind, SourceLocator

_LOCATOR_LABELS: Final[dict[LocatorKind, str]] = {
    LocatorKind.LINES: "Строки",
    LocatorKind.PAGE: "Страницы",
    LocatorKind.PARAGRAPH: "Абзацы",
    LocatorKind.TABLE_CELL: "Ячейка таблицы",
}


def source_view(pin: SourcePin) -> ProposalSource:
    return ProposalSource(
        id=pin.id,
        quote=pin.quote or "",
        locator=_source_locator(pin),
        view_url=f"/documents?version={pin.version_id}&fragment={pin.fragment_id}"
        if pin.fragment_id is not None
        else None,
    )


def _source_locator(pin: SourcePin) -> str:
    locator: SourceLocator | None = pin.locator
    if locator is None:
        return pin.section or "Источник"
    position: str = (
        str(locator.start) if locator.start == locator.end else f"{locator.start}-{locator.end}"
    )
    section: str = f" · {locator.section}" if locator.section else ""
    return f"{_LOCATOR_LABELS[locator.kind]} {position}{section}"
