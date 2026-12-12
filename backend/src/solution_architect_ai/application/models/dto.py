"""Shared Pydantic transport configuration, independent of feature contracts."""

from typing import ClassVar

from pydantic import BaseModel, ConfigDict


class DTO(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        from_attributes=True,
        json_schema_serialization_defaults_required=True,
    )
