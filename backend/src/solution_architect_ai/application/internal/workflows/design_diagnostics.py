"""Measure design generation without retaining source text or provider responses."""

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from time import monotonic
from typing import Final

from pydantic import BaseModel

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.models.inbound.proposal_models import ProposalStatus

logger: Final[logging.Logger] = logging.getLogger(__name__)


class ProposalStage(StrEnum):
    QUEUE = "queue"
    GENERATOR = "generator"
    PREVIEW = "preview"
    VALIDATION = "validation"
    PERSISTENCE = "persistence"


@dataclass(slots=True)
class ProposalTiming:
    budget: ExecutionBudget
    deadline_seconds: float
    started: float = field(default_factory=monotonic, init=False)
    stage: ProposalStage = field(default=ProposalStage.QUEUE, init=False)
    stage_started: float = field(init=False)
    durations_ms: dict[ProposalStage, int] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        self.stage_started = self.started

    def advance(self, stage: ProposalStage) -> None:
        now: float = monotonic()
        self.durations_ms[self.stage] = round((now - self.stage_started) * 1000)
        self.stage_started = now
        self.stage = stage

    def finish(self, result: ProposalStatus | None = None, *, reason: str | None = None) -> None:
        now: float = monotonic()
        self.durations_ms[self.stage] = round((now - self.stage_started) * 1000)
        if result is None and reason is None:
            # A late write may have lost to cancellation, expiry or a previous commit.
            reason = "not_running_or_expired"
        logger.log(
            logging.WARNING if reason else logging.INFO,
            "proposal_generation id=%s stage=%s attempt=%d elapsed_ms=%d queue_ms=%d "
            "generator_ms=%d preview_ms=%d validation_ms=%d persistence_ms=%d "
            "request_timeout_ms=%d deadline_ms=%d max_requests=%d network_retries=%d/%d "
            "corrections=%d/%d result=%s reason=%s",
            self.budget.proposal_id,
            self.stage,
            self.budget.requests,
            (now - self.started) * 1000,
            self.durations_ms.get(ProposalStage.QUEUE, 0),
            self.durations_ms.get(ProposalStage.GENERATOR, 0),
            self.durations_ms.get(ProposalStage.PREVIEW, 0),
            self.durations_ms.get(ProposalStage.VALIDATION, 0),
            self.durations_ms.get(ProposalStage.PERSISTENCE, 0),
            self.budget.request_timeout * 1000,
            self.deadline_seconds * 1000,
            self.budget.max_total_requests,
            self.budget.network_failures,
            self.budget.network_retries,
            self.budget.corrections,
            self.budget.correction_retries,
            result or "-",
            reason or "-",
        )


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
