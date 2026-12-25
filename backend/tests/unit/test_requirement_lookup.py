from typing import Final

import pytest

from solution_architect_ai.application.internal.context.discussion.requirement_lookup import (
    lookup_notice,
)
from solution_architect_ai.application.models.outbound.discussion_context_models import (
    PreparedDiscussion,
)

_CURRENT: Final[str] = "/requirements?run=current&requirement=hall"
_BASIS: Final[PreparedDiscussion] = PreparedDiscussion(
    [], {"r0": _CURRENT}, requirement_codes={"r0": "R-01"}
)


@pytest.mark.parametrize(
    "question",
    [
        "Что требует R-01? Дай ссылку.",
        "Покажи R\u201101",
        "Объясни FR-99 и SKU-R-77?",
        "Переведи текст. Вообразим новое требование R-99.",
        "Пример ссылки https://example.org/R-99?",
        "R-99. Предлагаю добавить новый платёжный модуль.",
    ],
)
def test_supported_and_non_lookup_turns_continue_to_the_model(question: str) -> None:
    assert lookup_notice(question, _BASIS) is None


def test_mixed_lookup_keeps_only_the_authorized_source_and_preserves_leading_zeroes() -> None:
    answer: str | None = lookup_notice("Сравни R-1, R\u201301 и R - 99. Что требует R-99?", _BASIS)
    assert answer is not None
    assert answer.count("R-99") == 1
    assert "R-1" in answer
    assert f"[R-01]({_CURRENT})" in answer
    assert "[R-99]" not in answer
    assert "](/requirements?run=current)" in answer


def test_out_of_context_code_cannot_borrow_an_older_link() -> None:
    no_source: PreparedDiscussion = PreparedDiscussion([], {}, requirement_codes={"r0": "R-01"})
    answer: str | None = lookup_notice("Покажи R-01", no_source)
    assert answer is not None
    assert "R-01" in answer
    assert "requirement=" not in answer


def test_multiple_sources_for_one_code_require_an_explicit_selection() -> None:
    prepared: PreparedDiscussion = PreparedDiscussion(
        [],
        {"r0": _CURRENT, "r1": "/requirements?run=current&requirement=client"},
        requirement_codes={"r0": "R-01", "r1": "R-01"},
    )
    answer: str | None = lookup_notice("R-01", prepared)
    assert answer is not None
    assert "несколько" in answer
    assert "requirement=" not in answer


def test_pinned_requirement_and_its_quote_do_not_make_a_lookup_ambiguous() -> None:
    prepared: PreparedDiscussion = PreparedDiscussion(
        [],
        {"f0": "/documents?version=1&fragment=hall", "r0": _CURRENT},
        requirement_codes={"f0": "R-01", "r0": "R-01"},
    )
    assert lookup_notice("Что задано в R-01?", prepared) is None
    answer: str | None = lookup_notice("Сравни R-01 и R-99", prepared)
    assert answer is not None
    assert f"[R-01]({_CURRENT})" in answer


def test_only_codes_are_echoed_never_untrusted_question_markup() -> None:
    answer: str | None = lookup_notice("Что задаёт [R\u201199](https://example.org/evil)?", None)
    assert answer is not None
    assert "R-99" in answer
    assert "https:" not in answer
