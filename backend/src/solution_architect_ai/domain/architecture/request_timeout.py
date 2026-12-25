"""Recognize explicit, unambiguous client deadlines for a single directed request."""

import re
from typing import Final

from solution_architect_ai.domain.architecture.checks import CheckOutcome

MAX_TIMEOUT_MS: Final[int] = 86_400_000
_TIMEOUT: Final[str] = r"(?:тайм[-\u2010\u2011 ]?аут|timeout)"
_BOUND: Final[re.Pattern[str]] = re.compile(
    r"(?:[:=]\s*|[—\u2013-]\s+)?(?:(?:не более|не должен превышать|<=|≤)\s*)?"
    r"(?P<amount>[0-9]{1,8})(?:[.,](?P<fraction>[0-9]{1,3}))?\s*"
    r"(?P<units>мс|ms|миллисекунд[аы]?|секунд[аы]?|\u0441|сек|s|seconds?)\.?"
)


def mentions_timeout(quote: str) -> bool:
    return re.search(rf"\b{_TIMEOUT}(?:[ауы]|ом|ов)?\b", quote, re.I) is not None


def _milliseconds(value: str) -> int | None:
    bound: re.Match[str] | None = _BOUND.fullmatch(value)
    if not bound:
        return None
    amount: int = int(bound["amount"])
    fraction: str = bound["fraction"] or ""
    if bound["units"].startswith(("м", "m")):
        if fraction:
            return None
    else:
        amount = amount * 1000 + int(fraction.ljust(3, "0"))
    return amount if 0 < amount <= MAX_TIMEOUT_MS else None


def request_limit_ms(quote: str, caller: str, receiver: str, *, single_binding: bool) -> int | None:
    """Only one explicit pair, or an unambiguous receiver on a single source-bound call."""
    text: str = " ".join(quote.casefold().split())
    text = re.sub(r"^(?:r|n|nfr)-[0-9]+[.:]?\s+", "", text)
    left: str = re.escape(" ".join(caller.casefold().split()))
    right: str = re.escape(" ".join(receiver.casefold().split()))
    heading: str = rf"{_TIMEOUT}(?: запроса| вызова)?"
    route: str = rf"{left}\s*(?:→|⇒|->)\s*{right}"
    prefix: re.Match[str] | None = re.match(
        rf"(?:{route}\s*:\s*{heading}|{heading} {route})\s*", text
    )
    if prefix is None and single_binding:
        # A narrow Russian dative form, e.g. «запроса к каталогу».
        target: str = (
            right + r"\u0443?" if re.fullmatch(r"[ёа-я]+[бвгджзклмнпрстфхцчшщ]", right) else right
        )
        prefix = re.match(rf"{heading} к {target}(?!\w)\s*", text)
    return _milliseconds(text[prefix.end() :]) if prefix else None


def request_outcome(
    limit_ms: int, elapsed_us: int, *, timed_out: bool, status_code: int | None
) -> CheckOutcome:
    """Evaluate a single measured response, without rounding a late sample down to the limit."""
    cutoff_us: int = limit_ms * 1000
    if timed_out and elapsed_us >= cutoff_us:
        return CheckOutcome.VIOLATION
    if status_code is None or not 200 <= status_code < 300:
        return CheckOutcome.NOT_RUN
    return CheckOutcome.PASSED if elapsed_us <= cutoff_us else CheckOutcome.VIOLATION
