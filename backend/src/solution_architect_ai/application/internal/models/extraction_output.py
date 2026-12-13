from collections.abc import Sequence
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from solution_architect_ai.application.internal.validation.source_language import (
    validate_source_language,
)
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.outbound.evidence_models import Content, Evidence
from solution_architect_ai.domain.requirements import RequirementCategory

type StatementCategory = Literal[
    RequirementCategory.FUNCTIONAL,
    RequirementCategory.NON_FUNCTIONAL,
    RequirementCategory.BUSINESS_GOAL,
    RequirementCategory.SYSTEM_BOUNDARY,
    RequirementCategory.STAKEHOLDER,
    RequirementCategory.DATA,
    RequirementCategory.CONSTRAINT,
]


class ExtractedRequirement(DTO):
    category: StatementCategory
    original_text: Content = Field(
        description="Complete source wording, including all clauses and scope."
    )
    normalized_text: Content = Field(
        description=(
            "Lossless standalone source-language statement: retain every condition, "
            "exception, negation and scope."
        )
    )
    evidence: Annotated[list[Evidence], Field(min_length=1, max_length=20)]


class ExtractedGap(DTO):
    description: Content = Field(
        description="Unresolved information, in the cited source language."
    )
    evidence: Annotated[list[Evidence], Field(min_length=1, max_length=20)]


class ExtractedContradiction(DTO):
    description: Content = Field(
        description="Conflicting statements, in the cited source language."
    )
    evidence: Annotated[list[Evidence], Field(min_length=2, max_length=20)]


class RequirementsExtraction(DTO):
    requirements: Annotated[list[ExtractedRequirement], Field(max_length=500)]
    gaps: Annotated[list[ExtractedGap], Field(max_length=100)]
    contradictions: Annotated[list[ExtractedContradiction], Field(max_length=100)]

    @model_validator(mode="after")
    def preserve_source_language(self) -> Self:
        requirement: ExtractedRequirement
        index: int
        for index, requirement in enumerate(self.requirements):
            source: str = " ".join(evidence.quote for evidence in requirement.evidence)
            validate_source_language(
                source, requirement.original_text, field_path=f"requirements.{index}.original_text"
            )
            validate_source_language(
                source,
                requirement.normalized_text,
                field_path=f"requirements.{index}.normalized_text",
            )
        issue: ExtractedGap | ExtractedContradiction
        groups: tuple[tuple[str, Sequence[ExtractedGap | ExtractedContradiction]], ...] = (
            ("gaps", self.gaps),
            ("contradictions", self.contradictions),
        )
        collection: str
        issues: Sequence[ExtractedGap | ExtractedContradiction]
        for collection, issues in groups:
            for index, issue in enumerate(issues):
                validate_source_language(
                    " ".join(evidence.quote for evidence in issue.evidence),
                    issue.description,
                    field_path=f"{collection}.{index}.description",
                )
        return self


class NonRequirementFragment(DTO):
    fragment_id: Content
    kind: Literal["heading", "bibliographic"]
    reason: Content


class RequirementsInventory(RequirementsExtraction):
    requirements: Annotated[
        list[ExtractedRequirement],
        Field(
            max_length=500,
            description=(
                "Inventory all factual clauses, including exclusions and existing assets. "
                "Normalization only cleans layout and resolves subjects; prefer verbatim source "
                "wording, never summarize away qualifiers, permissions, time bases or negations."
            ),
        ),
    ]
    non_requirement_fragments: list[NonRequirementFragment] = Field(
        default_factory=list,
        max_length=500,
        description=(
            "Exact fragment_id values of headings or bibliographic metadata ONLY. "
            "Descriptive statements about existing systems, interfaces, access, data, scope "
            "exclusions or constraints MUST be requirements (e.g. system_boundary), never metadata."
        ),
    )


def extraction_output_schema(prompt_version: str) -> type[RequirementsExtraction]:
    return RequirementsInventory if prompt_version == "extract-9" else RequirementsExtraction
