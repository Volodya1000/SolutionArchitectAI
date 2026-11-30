from dataclasses import dataclass

from solution_architect_ai.application.protocols.outbound.retry_protocols import RetrySettings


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

    def retry_settings(self) -> RetrySettings:
        return RetrySettings(
            max_attempts=min(self.retries + 1, self.requests),
            backoff=self.backoff,
            backoff_max=self.backoff_max,
            jitter=self.jitter,
        )
