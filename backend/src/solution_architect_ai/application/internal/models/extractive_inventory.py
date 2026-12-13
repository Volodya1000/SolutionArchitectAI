from typing import Annotated, Literal

from pydantic import Field

from solution_architect_ai.application.internal.models.extraction_output import (
    NonRequirementFragment,
    StatementCategory,
)
from solution_architect_ai.application.internal.models.source_selection import SourceIdentifiers
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.domain.requirements import RequirementCategory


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


class ClassifiedRow(DTO):
    category: StatementCategory | Literal["document_title", "section_heading", "author_or_revision"]
    source_fragment_ids: SourceIdentifiers


class ClassifiedInventory(DTO):
    rows: Annotated[list[ClassifiedRow], Field(max_length=1000)]
    contradictions: Annotated[list[SelectedContradiction], Field(max_length=100)]

    def inventory(self) -> ExtractiveInventory:
        metadata: list[NonRequirementFragment] = []
        requirements: list[SelectedRequirement] = []
        for row in self.rows:
            if isinstance(row.category, RequirementCategory):
                requirements.append(
                    SelectedRequirement(
                        category=row.category, source_fragment_ids=row.source_fragment_ids
                    )
                )
            else:
                metadata.extend(
                    NonRequirementFragment(
                        fragment_id=alias, kind=row.category, reason=row.category
                    )
                    for alias in row.source_fragment_ids
                )
        return ExtractiveInventory(
            requirements=requirements,
            non_requirement_fragments=metadata,
            contradictions=self.contradictions,
        )
