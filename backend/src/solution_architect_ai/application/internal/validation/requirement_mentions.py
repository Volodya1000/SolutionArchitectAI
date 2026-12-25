"""Recognize source-declared requirement IDs separately from generated citations."""

import re
from collections.abc import Iterable
from typing import Final

NUMBER_DASH: Final[str] = r"[^\S\r\n]*[-\u2010-\u2014\u2212][^\S\r\n]*"
_DECLARATION: Final[re.Pattern[str]] = re.compile(
    rf"^\s*(?:\|\s*)?(?:\*\*)?R{NUMBER_DASH}([0-9]{{1,5}})(?:\*\*)?(?=$|\s|[|:.)])",
    re.IGNORECASE,
)
# A run can contain R-01 and R-1 as distinct items. Preserve leading zeroes.
MENTION: Final[re.Pattern[str]] = re.compile(
    r"(?<!\w)(?<![A-Za-z]-)(?P<emphasis>_{1,2})?"
    rf"(?P<code>R(?P<dash>{NUMBER_DASH})?(?P<number>[0-9]+))"
    r"(?(emphasis)(?P=emphasis))(?!\w)",
    re.IGNORECASE,
)


def requirement_code(original: str) -> str | None:
    found: re.Match[str] | None = _DECLARATION.match(original)
    return "R-" + found[1] if found else None


def unknown_requirement_codes(
    text: str, originals: Iterable[str], *, compact: bool = True
) -> list[str]:
    """Return the first spelling of each unknown ID in encounter order.

    Use compact=False if R1, R2, ... are internal aliases validated separately.
    A cross-reference in a requirement's prose never declares another item.
    """
    declared: set[str | None] = {requirement_code(original) for original in originals}
    unknown: dict[str, str] = {}
    match: re.Match[str]
    for match in MENTION.finditer(text):
        if not compact and not match["dash"]:
            continue
        key: str = "R-" + match["number"]
        if key not in declared:
            unknown.setdefault(key, match["code"])
    return list(unknown.values())
