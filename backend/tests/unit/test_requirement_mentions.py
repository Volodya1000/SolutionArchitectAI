from typing import Final

import pytest

from solution_architect_ai.application.internal.validation.requirement_mentions import (
    requirement_code,
    unknown_requirement_codes,
)

ORIGINALS: Final[tuple[str, ...]] = (
    "R-01. Соблюдать также R-99.",
    "| **R-02** | Остатки на складе. |",
    "Архив изменён по R-25.",
)


def test_check_every_code_against_declarations_not_cross_references() -> None:
    text: str = "R-01,R-02/R-03. R-99 и R-25. См. R-03. Ещё R88."
    assert unknown_requirement_codes(text, ORIGINALS) == ["R-03", "R-99", "R-25", "R88"]


def test_skip_internal_indices_only_when_requested() -> None:
    text: str = "R1 → R2 и A1, R4 ссылается на R-33"
    assert unknown_requirement_codes(text, ORIGINALS, compact=False) == ["R-33"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (" R-01:данные", "R-01"),
        ("R-03.Требование", "R-03"),
        ("| R-02 | Счёт |", "R-02"),
        ("**R-987** заголовок", "R-987"),
        ("R-01", "R-01"),
        ("согласно R-09", None),
        ("Описание\nR-09. Вложенная цитата", None),
        ("Номер R01 внутри текста", None),
        ("R-09abc", None),
        ("| другое | R-02 |", None),
    ],
)
def test_extract_only_leading_declared_code(text: str, expected: str | None) -> None:
    assert requirement_code(text) == expected


def test_recognise_nonbreaking_hyphens_and_leave_identifiers_intact() -> None:
    text: str = "R\u201101 · R01, R\u201107, R-07, R-0001. SKU-R-77 / ERR-45 / R11A"
    assert unknown_requirement_codes(text, ORIGINALS) == ["R\u201107", "R-0001"]


def test_emphasized_and_spaced_numbers_are_checked_without_matching_sku_components() -> None:
    text: str = "_R-01_, __R-54__, R - 54, R - 66, SKU_R-66_B."
    assert unknown_requirement_codes(text, ORIGINALS) == ["R-54", "R - 66"]
