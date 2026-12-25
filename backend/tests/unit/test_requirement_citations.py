from typing import Final

import pytest

from solution_architect_ai.application.internal.context.discussion.discussion_citations import (
    DiscussionCitationStream,
)

_FIRST: Final[str] = "/requirements?run=abc&requirement=first"
_SECOND: Final[str] = "/requirements?run=abc&requirement=second"
_REFERENCES: Final[dict[str, str]] = {"r0": _FIRST, "r1": _SECOND}
_CODES: Final[dict[str, str]] = {"r0": "R-17", "r1": "R-09"}


def render(chunks: list[str]) -> str:
    stream: DiscussionCitationStream = DiscussionCitationStream(
        _REFERENCES, requirement_codes=_CODES
    )
    return "".join(stream.feed(chunk) for chunk in chunks) + stream.feed("", final=True)


@pytest.mark.parametrize(
    "answer",
    [
        "Согласно R-99.",
        "См. R99.",
        "[R-99](ref:r0)",
        "[R-17](ref:r1)",
        "[условие](ref:r99)",
        "ref:R-1",
        "[ref:R-1](ref:r1)",
        "[условие](/requirements?run=abc&requirement=forged)",
        "/requirements?run=abc&requirement=forged",
        "[r99]",
        "ref:r35",
        "R-09,R-100",
        "r88",
    ],
)
def test_unknown_or_misattributed_requirement_never_becomes_a_fact_or_link(answer: str) -> None:
    result: str = render([answer])
    assert "ссылка не подтверждена" in result
    assert "Проверьте ссылки на требования" in result
    assert "[Сверить требования](/requirements?run=abc)" in result
    assert "requirement=" not in result
    assert "ref:" not in result
    assert "R-99" not in result
    assert "r99" not in result
    assert render(list(answer)) == result


def test_aliases_resolve_only_to_actual_codes_in_the_current_call() -> None:
    answer: str = "[r0], [R-09](ref:r1), ref:r0, r1."
    expected: str = f"[R-17]({_FIRST}), [R-09]({_SECOND}), [R-17]({_FIRST}), [R-09]({_SECOND})."
    assert render([answer]) == expected
    assert render(list(answer)) == expected


def test_valid_codes_and_non_requirement_identifiers_stay_readable_at_any_stream_split() -> None:
    answer: str = "R-17/R09, FR-44, XR99, SKU-R-07. Обычный текст."
    for split in range(len(answer) + 1):
        assert render([answer[:split], answer[split:]]) == answer


def test_no_requirements_in_context_works_for_plain_chat_and_preserves_normal_links() -> None:
    stream: DiscussionCitationStream = DiscussionCitationStream(None, requirement_codes={})
    answer: str = "[Сайт](https://example.org) R-22 и [запись](ref:r0)."
    result: str = stream.feed(answer, final=True)
    assert result.startswith("[Сайт](https://example.org)")
    assert "R-22" not in result
    assert "ref:r0" not in result
    assert result.count("Проверьте ссылки на требования") == 1
    assert "[Сверить требования](/requirements)" in result
