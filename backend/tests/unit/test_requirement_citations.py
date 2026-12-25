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
        "_R-99_",
        "__R-99__",
        "R - 99",
        "R-\u00a099",
        "[условие](ref:r\u201199)",
        "[_R-99_](ref:r0)",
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


def test_unknown_number_quoted_in_a_denial_has_no_duplicate_quotes_or_false_target() -> None:
    answer: str = "Реестр не содержит требования «R-99». Есть R-17."
    expected: str = "Реестр не содержит требования «ссылка не подтверждена». Есть R-17."
    for split in range(len(answer) + 1):
        checked: str = render([answer[:split], answer[split:]])
        assert checked.partition("\n")[0] == expected
        assert checked.count("[Сверить требования]") == 1


def test_aliases_resolve_only_to_actual_codes_in_the_current_call() -> None:
    answer: str = "[r0], [R-09](ref:r1), ref:r0, r1."
    expected: str = f"[R-17]({_FIRST}), [R-09]({_SECOND}), [R-17]({_FIRST}), [R-09]({_SECOND})."
    assert render([answer]) == expected
    assert render(list(answer)) == expected


def test_valid_codes_and_non_requirement_identifiers_stay_readable_at_any_stream_split() -> None:
    answer: str = "R-17/R09, FR-44, XR99, SKU-R-07, SKU_R-99, _R-09_. Обычный текст."
    for split in range(len(answer) + 1):
        assert render([answer[:split], answer[split:]]) == answer


def test_authorized_direct_links_are_validated_against_their_own_codes() -> None:
    allowed: str = f"[R-17]({_FIRST})"
    assert render(list(allowed)) == allowed
    mismatch: str = render([f"[R-17]({_SECOND})"])
    assert "ссылка не подтверждена" in mismatch
    assert "requirement=" not in mismatch


def test_url_path_is_not_a_requirement_mention_or_an_alias() -> None:
    url: str = "https://example.org/R-99/r1"
    assert render(list(url)) == f"`{url}`"


def test_a_second_opening_bracket_keeps_the_inner_reference_independent_of_the_chunk() -> None:
    answer: str = "[R-99[R-17](ref:r0)]"
    result: str = render([answer])
    assert "R-99" not in result
    assert f"[R-17]({_FIRST})" in result
    assert render(list(answer)) == result


def test_no_requirements_in_context_works_for_plain_chat_and_preserves_normal_links() -> None:
    stream: DiscussionCitationStream = DiscussionCitationStream(None, requirement_codes={})
    answer: str = "[Сайт](https://example.org) R-22 и [запись](ref:r0)."
    result: str = stream.feed(answer, final=True)
    assert result.startswith("[Сайт](https://example.org)")
    assert "R-22" not in result
    assert "ref:r0" not in result
    assert result.count("Проверьте ссылки на требования") == 1
    assert "[Сверить требования](/requirements)" in result
