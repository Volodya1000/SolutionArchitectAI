from pathlib import Path
from typing import Final

import pytest

from solution_architect_ai.application.models.inbound.timeout_measurement import (
    HttpObservation,
    RequestMeasurement,
    TimeoutPlan,
)
from tools.measure_timeout import measure_loopback

pytestmark: Final[list[pytest.MarkDecorator]] = [pytest.mark.anyio, pytest.mark.integration]
EXAMPLE: Final[Path] = Path(__file__).parents[3] / "docs/examples/request-timeout/plan.json"


async def test_probe_observes_a_real_loopback_response_and_client_cutoff() -> None:
    plan: TimeoutPlan = TimeoutPlan.model_validate_json(EXAMPLE.read_bytes())
    fast: RequestMeasurement = await measure_loopback(plan, delay_ms=0)
    assert fast.environment == "loopback"
    assert fast.result == HttpObservation(kind="response", status_code=204)
    assert fast.plan == plan
    short: TimeoutPlan = plan.model_copy(update={"limit_ms": 20})
    delayed: RequestMeasurement = await measure_loopback(short, delay_ms=2000)
    assert delayed.result.kind == "timeout"
    assert delayed.timeout_ms == 20
    assert delayed.simulated_delay_ms == 2000
    assert delayed.run_id != fast.run_id
