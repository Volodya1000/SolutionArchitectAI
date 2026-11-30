from dataclasses import dataclass
from enum import StrEnum


class StructuredMode(StrEnum):
    NATIVE_JSON_SCHEMA = "native_json_schema"
    JSON_TEXT = "json_text"


@dataclass(frozen=True)
class ModelProfile:
    name: str
    mode: StructuredMode
    context_window: int
    output_limit: int
    service_tokens: int = 0
