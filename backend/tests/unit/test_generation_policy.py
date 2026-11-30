import pytest

from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.protocols.outbound.retry_protocols import RetrySettings


@pytest.mark.parametrize(
    ("retries", "requests", "attempts"),
    [(0, 5, 1), (4, 1, 1), (1, 2, 2), (3, 9, 4), (8, 3, 3)],
)
def test_retry_settings_apply_retry_and_request_caps(
    retries: int, requests: int, attempts: int
) -> None:
    policy: GenerationPolicy = GenerationPolicy(
        concurrency=7,
        deadline=60,
        retries=retries,
        requests=requests,
        backoff=0.5,
        input_budget=4096,
        backoff_max=3,
        jitter=0.2,
    )

    assert policy.retry_settings() == RetrySettings(attempts, 0.5, 3, 0.2)
