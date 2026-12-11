from dataclasses import dataclass
from enum import StrEnum


class StructuredMode(StrEnum):
    NATIVE_JSON_SCHEMA = "native_json_schema"
    JSON_TEXT = "json_text"


def input_token_budget(
    context_window: int,
    output_limit: int,
    service_tokens: int,
    input_limit: int | None,
    *,
    shared_context: bool,
) -> int:
    available: int = context_window - (output_limit if shared_context else 0)
    return min(available, input_limit if input_limit is not None else available) - service_tokens


@dataclass(frozen=True)
class ModelProfile:
    name: str
    mode: StructuredMode
    context_window: int
    output_limit: int
    service_tokens: int = 0
    input_limit: int | None = None
    shared_context: bool = True

    def __post_init__(self) -> None:
        if (
            self.output_limit <= 0
            or self.service_tokens < 0
            or (self.input_limit is not None and self.input_limit <= 0)
            or self.input_budget <= 0
        ):
            raise ValueError("Invalid model profile: input and output budgets must be positive")

    @property
    def input_budget(self) -> int:
        """Provider input cap, optionally constrained by a shared input/output window."""
        return input_token_budget(
            self.context_window,
            self.output_limit,
            self.service_tokens,
            self.input_limit,
            shared_context=self.shared_context,
        )
