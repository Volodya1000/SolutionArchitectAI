from dataclasses import dataclass


@dataclass(frozen=True)
class GenerationPolicy:
    concurrency: int
    deadline: float
    retries: int
    requests: int
    backoff: float
    input_budget: int
    backoff_max: float = 2
    jitter: float = 0.1
