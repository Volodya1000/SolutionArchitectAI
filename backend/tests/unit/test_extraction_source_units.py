from collections import Counter
from typing import Final
from uuid import UUID

from solution_architect_ai.application.internal.context.context_models import (
    ContextPack,
    ContextPolicy,
)
from solution_architect_ai.application.internal.context.extraction_context_builder import (
    ExtractionContextBuilder,
)
from solution_architect_ai.application.models.inbound.model_profile import StructuredMode
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.parsers.pdf_parser import page_fragments

POLICY: Final[ContextPolicy] = ContextPolicy(12288, 6912, 256, StructuredMode.JSON_TEXT, 2)


def layout_document(lines: list[str], *, page: int = 1) -> ParsedDocument:
    text: str = "\n".join(lines)
    version: UUID = UUID(int=2)
    return ParsedDocument(
        UUID(int=1),
        version,
        "a" * 64,
        "documents-v1",
        text,
        tuple(page_fragments(version, page, text)),
    )


def wrapped_table() -> tuple[ParsedDocument, frozenset[str]]:
    lines: list[str] = ["CODE       Условие"]
    lines.extend(
        f"AX-{index:02}       Независимое условие: сохранить исходное значение и сообщить результат обработки оператору."
        for index in range(20)
    )
    start: int = len(lines)
    lines.extend(
        [
            "ZX-72       Сохранять записи за последние десять суток по календарю источника.",
            "            Начало новых суток закрывает доступ к устаревшим записям.",
            "            Удаление из рабочего хранилища завершается до согласованного времени.",
            "            Повторная доставка устаревшей записи отклоняется.",
            "            Восстановление завершается очисткой до открытия доступа.",
            "            Дубликат по исходному номеру не добавляется повторно.",
            "            Дату записи определяет исходная система.",
        ]
    )
    end: int = len(lines)
    lines.extend(
        f"BY-{index:02}       Следующее независимое условие: проверить значение и вернуть состояние внешнему потребителю."
        for index in range(12)
    )
    source: ParsedDocument = layout_document(lines)
    return source, frozenset(str(fragment.fragment_id) for fragment in source.fragments[start:end])


def test_whole_hanging_layout_unit_is_primary_in_one_window_when_it_fits() -> None:
    source: ParsedDocument
    identifiers: frozenset[str]
    source, identifiers = wrapped_table()
    builder: ExtractionContextBuilder = ExtractionContextBuilder(
        LangChainTokenCounter(2, chat_prompt=False), POLICY
    )
    pack: ContextPack = builder.build((source,), "")

    assert any(identifiers <= (part.primary_fragment_ids or frozenset()) for part in pack.parts)
    assert Counter(
        str(fragment.fragment_id)
        for part in pack.parts
        for fragment in part.fragments
        if part.owns_source(str(fragment.fragment_id))
    ) == Counter(str(fragment.fragment_id) for fragment in source.fragments)
    assert all(builder.fits(part.fragments, "", part.primary_fragment_ids) for part in pack.parts)
    assert {
        fragment.fragment_id: (fragment.text, fragment.locator) for fragment in source.fragments
    } == {
        fragment.fragment_id: (fragment.text, fragment.locator)
        for part in pack.parts
        for fragment in part.fragments
    }
