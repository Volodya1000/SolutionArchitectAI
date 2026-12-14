"""One declared same-day wall-clock bound. No inference from prose or schedule."""

import re
from typing import Final

from solution_architect_ai.domain.architecture.checks import CheckOutcome
from solution_architect_ai.domain.architecture.model import AccessMode

CLOCK: Final[str] = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"


def deadline_outcome(
    actual: str | None,
    limit: str,
    zone: str,
    access: AccessMode,
    applies_to: AccessMode | None,
    *,
    verified: bool,
) -> CheckOutcome:
    if not verified or not re.fullmatch(CLOCK, limit):
        return CheckOutcome.NOT_RUN
    if applies_to is not None:
        if access == AccessMode.NOT_APPLICABLE:
            return CheckOutcome.NOT_RUN
        if access != applies_to:
            return CheckOutcome.NOT_APPLICABLE
    if actual is None or not actual.strip():
        return CheckOutcome.VIOLATION
    clock: str = actual.strip().removesuffix(f" {zone}")
    if not re.fullmatch(CLOCK, clock):
        return CheckOutcome.NOT_RUN
    return CheckOutcome.PASSED if clock <= limit else CheckOutcome.VIOLATION
