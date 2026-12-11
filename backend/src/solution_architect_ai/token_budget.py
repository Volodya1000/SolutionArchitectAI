from dataclasses import dataclass


@dataclass(frozen=True)
class TokenBudget:
    context_window: int
    output_limit: int
    service_tokens: int
    input_limit: int | None = None
    shared_context: bool = True

    def __post_init__(self) -> None:
        invalid_input: bool = self.input_limit is not None and self.input_limit <= 0
        if (
            self.context_window <= 0
            or self.output_limit <= self.service_tokens
            or self.service_tokens < 0
            or invalid_input
            or self.input_budget <= 0
        ):
            raise ValueError("Invalid token budget: input and output budgets must be positive")

    @property
    def input_budget(self) -> int:
        available: int = self.context_window - (self.output_limit if self.shared_context else 0)
        return (
            min(available, self.input_limit if self.input_limit is not None else available)
            - self.service_tokens
        )
