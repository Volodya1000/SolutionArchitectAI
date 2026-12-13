from typing import Annotated

from pydantic import Field

from solution_architect_ai.application.internal.models.extraction_output import (
    NonRequirementFragment,
    StatementCategory,
)
from solution_architect_ai.application.internal.models.source_selection import SourceIdentifiers
from solution_architect_ai.application.models.dto import DTO


class SelectedRequirement(DTO):
    category: StatementCategory
    source_fragment_ids: SourceIdentifiers = Field(
        description="Complete clause in source order, including conditions and all related table cells."
    )


class SelectedContradiction(DTO):
    source_fragment_ids: Annotated[list[str], Field(min_length=2, max_length=20)]


class ExtractiveInventory(DTO):
    requirements: Annotated[list[SelectedRequirement], Field(max_length=500)]
    contradictions: Annotated[list[SelectedContradiction], Field(max_length=100)]
    non_requirement_fragments: Annotated[list[NonRequirementFragment], Field(max_length=500)]
