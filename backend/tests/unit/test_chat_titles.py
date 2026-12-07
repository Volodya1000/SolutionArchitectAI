from typing import Final

import pytest

from solution_architect_ai.domain.chat_titles import automatic_chat_title

CASES: Final[list[tuple[str, str]]] = [
    ("# **Архитектура** [платежей](https://example.test)\nDetails", "Архитектура платежей"),
    ("> - `Каталог` и _поиск_", "Каталог и поиск"),
    ("![Портрет](https://example.test/image.png)", "Портрет"),
    ("\n```\nSynthetic example\n```", "Synthetic example"),
    ("| Требование | Details |", "Требование Details"),
    ("**_~`", "Новый чат"),
    ("Q" * 120, "Q" * 79 + "…"),
]


@pytest.mark.parametrize(("content", "expected"), CASES)
def test_title_is_short_readable_text(content: str, expected: str) -> None:
    assert automatic_chat_title(content) == expected
