from dataclasses import dataclass


@dataclass(frozen=True)
class SketchGenerationPolicy:
    requests: int
    deadline: float
    request_timeout: float
    network_retries: int
    validation_retries: int
