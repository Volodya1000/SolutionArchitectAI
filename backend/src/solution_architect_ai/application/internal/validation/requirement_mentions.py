"""Recognize source-declared requirement IDs separately from generated citations."""

import re
from collections.abc import Iterable
from typing import Final

_DASH: Final[str] = r"[-\u2010-\u2014\u2212]"
_DECLARATION: Final[re.Pattern[str]] = re.compile(
    rf"^\s*(?:\|\s*)?(?:\*\*)?R{_DASH}([0-9]{{1,5}})(?:\*\*)?(?=$|\s|[|:.)])",
    re.IGNORECASE,
)
# A run can contain R-01 and R-1 as distinct items. Preserve leading zeroes.
MENTION: Final[re.Pattern[str]] = re.compile(
    rf"(?<!\w)(?<![A-Za-z]-)R(?P<dash>{_DASH})?(?P<number>[0-9]+)(?!\w)",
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
            unknown.setdefault(key, match[0])
    return list(unknown.values())
