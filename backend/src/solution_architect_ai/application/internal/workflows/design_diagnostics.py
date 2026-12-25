"""Measure design generation without retaining source text or provider responses."""

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from time import monotonic
from typing import Final

from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget

logger: Final[logging.Logger] = logging.getLogger(__name__)


@dataclass(slots=True)
class AttemptTiming:
    started: float = field(default_factory=monotonic)
    validation_started: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0

    def log(self, budget: ExecutionBudget, schema: type[BaseModel], failure: str | None) -> None:
        if budget.proposal_id is None and budget.sketch_id is None:
            return
        finished: float = monotonic()
        received: float = (
            self.validation_started if self.validation_started is not None else finished
        )
        logger.log(
            logging.WARNING if failure else logging.INFO,
            "%s id=%s schema=%s attempt=%d stage=%s elapsed_ms=%d request_ms=%d validation_ms=%d "
            "input_tokens=%s output_tokens=%s reason=%s",
            "proposal_attempt" if budget.proposal_id else "sketch_attempt",
            budget.proposal_id or budget.sketch_id,
            schema.__name__,
            budget.requests,
            "validation" if self.validation_started is not None else "request",
            (finished - self.started) * 1000,
            (received - self.started) * 1000,
            (finished - received) * 1000,
            self.input_tokens or None,
            self.output_tokens or None,
            failure or "-",
        )


@contextmanager
def measure_attempt(budget: ExecutionBudget, schema: type[BaseModel]) -> Iterator[AttemptTiming]:
    timing: AttemptTiming = AttemptTiming()
    failure: str | None = "execution_failed"
    try:
        yield timing
        failure = None
    except StructuredGenerationFailure as error:
        failure = error.safe_reason
        raise
    except asyncio.CancelledError:
        failure = (
            StructuredErrorCode.DEADLINE_EXCEEDED
            if monotonic() >= budget.deadline
            else StructuredErrorCode.CANCELLED
        )
        raise
    finally:
        timing.log(budget, schema, failure)
