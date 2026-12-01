"""The model selects one bounded intent; it never receives a write command schema."""

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

type DesignText = Annotated[str, Field(min_length=1, max_length=2000)]
type DesignRef = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Z][1-9][0-9]*$")]


class DesignRecord(BaseModel):
    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid", frozen=True, strict=True, str_strip_whitespace=True, allow_inf_nan=False
    )


class DesignCitation(DesignRecord):
    model_config: ClassVar[ConfigDict] = ConfigDict(str_strip_whitespace=False)
    ref: DesignRef
    quote: Annotated[str, Field(min_length=1, max_length=2000)]

    @field_validator("quote")
    @classmethod
    def nonblank_quote(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Quote must not be blank")
        return value


class DesignClaim(DesignRecord):
    statement: DesignText
    evidence: Annotated[list[DesignCitation], Field(min_length=1, max_length=16)]


class ReuseComponent(DesignRecord):
    tag: Literal["reuse_component"]
    existing_ref: DesignRef


class CreateInternalComponent(DesignRecord):
    tag: Literal["create_internal_component"]
    local_key: Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")]
    name: Annotated[str, Field(min_length=1, max_length=200)]
    owner_ref: DesignRef
    responsibility: DesignText
    necessity: DesignText


type ComponentChoice = Annotated[
    ReuseComponent | CreateInternalComponent, Field(discriminator="tag")
]


class CandidateAssessment(DesignRecord):
    existing_ref: DesignRef
    reason: DesignClaim


class DesignAlternative(DesignRecord):
    description: DesignText
    consequences: DesignText
    boundaries: DesignText
    evidence: Annotated[list[DesignCitation], Field(min_length=1, max_length=16)]


class DesignProposal(DesignRecord):
    tag: Literal["propose"]
    requirement_ref: DesignRef
    choice: ComponentChoice
    rationale: DesignClaim
    considered_candidates: Annotated[list[CandidateAssessment], Field(min_length=1, max_length=30)]
    alternative: DesignAlternative
    unknown_conditions: Annotated[list[DesignText], Field(max_length=10)]


class DesignNeedsInput(DesignRecord):
    tag: Literal["needs_input"]
    question: DesignText
    gap: DesignText
    dependent_decision: DesignText
    available_evidence: Annotated[list[DesignCitation], Field(max_length=16)]


class DesignResponse(DesignRecord):
    result: Annotated[DesignProposal | DesignNeedsInput, Field(discriminator="tag")]
