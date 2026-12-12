from typing import Annotated, ClassVar, Literal
from uuid import UUID

from pydantic import ConfigDict, Field, JsonValue, TypeAdapter, field_validator, model_validator
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaMode

from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO

type DesignText = Annotated[str, Field(min_length=1, max_length=2000)]
type DesignRef = Annotated[str, Field(min_length=1, max_length=32, pattern=r"^[A-Z][1-9][0-9]*$")]


class DesignRecord(ImmutableDTO):
    model_config: ClassVar[ConfigDict] = ConfigDict(
        extra="forbid",
        frozen=True,
        strict=True,
        str_strip_whitespace=True,
        allow_inf_nan=False,
        from_attributes=False,
        json_schema_serialization_defaults_required=False,
    )

    @model_validator(mode="before")
    @classmethod
    def immutable_arrays(cls, value: object) -> object:
        if isinstance(value, dict):
            return {
                key: tuple(item) if isinstance(item, list) else item for key, item in value.items()
            }
        return value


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
    evidence: Annotated[tuple[DesignCitation, ...], Field(min_length=1, max_length=16)]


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
    evidence: Annotated[tuple[DesignCitation, ...], Field(min_length=1, max_length=16)]


class DesignProposal(DesignRecord):
    tag: Literal["propose"]
    requirement_ref: DesignRef
    choice: ComponentChoice
    rationale: DesignClaim
    considered_candidates: Annotated[tuple[CandidateAssessment, ...], Field(max_length=30)]
    alternative: DesignAlternative
    unknown_conditions: Annotated[tuple[DesignText, ...], Field(max_length=10)]


class DesignNeedsInput(DesignRecord):
    tag: Literal["needs_input"]
    question: DesignText
    gap: DesignText
    dependent_decision: DesignText
    available_evidence: Annotated[tuple[DesignCitation, ...], Field(max_length=16)]


class DataSetOperation(DesignRecord):
    tag: Literal["upsert_data_set"]
    local_key: Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")]
    existing_ref: DesignRef | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    owner_ref: DesignRef
    storage_ref: DesignRef | None
    periodicity: DesignText
    readiness: DesignText | None = None
    classification: DesignText | None = None
    retention_period: DesignText | None = None
    clear_fields: tuple[Literal["readiness", "classification", "retention_period"], ...] = Field(
        default_factory=tuple
    )
    evidence: Annotated[tuple[DesignCitation, ...], Field(min_length=1, max_length=16)]


class DataFlowOperation(DesignRecord):
    tag: Literal["upsert_data_flow"]
    local_key: Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")]
    existing_ref: DesignRef | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    source_ref: DesignRef
    target_ref: DesignRef
    data_refs: Annotated[tuple[str, ...], Field(min_length=1, max_length=16)]
    access_mode: Literal["not_applicable", "read", "write", "read_write"]
    periodicity: DesignText
    transfer_window: DesignText | None = None
    readiness: DesignText | None = None
    clear_fields: tuple[Literal["transfer_window", "readiness"], ...] = Field(default_factory=tuple)
    evidence: Annotated[tuple[DesignCitation, ...], Field(min_length=1, max_length=16)]


type DataOperation = Annotated[DataSetOperation | DataFlowOperation, Field(discriminator="tag")]


class DesignDataProposal(DesignRecord):
    tag: Literal["propose_data_flow"]
    requirement_ref: DesignRef
    operations: Annotated[tuple[DataOperation, ...], Field(min_length=1, max_length=4)]
    rationale: DesignClaim
    alternative: DesignAlternative
    unknown_conditions: Annotated[tuple[DesignText, ...], Field(max_length=10)]


class InterfaceOperation(DesignRecord):
    tag: Literal["upsert_interface"]
    local_key: Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")]
    existing_ref: DesignRef | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    owner_ref: DesignRef
    protocol: Annotated[str, Field(min_length=1, max_length=100)]
    port: Annotated[int, Field(ge=1, le=65535)] | None
    security: DesignText
    evidence: Annotated[tuple[DesignCitation, ...], Field(min_length=1, max_length=16)]


class InteractionOperation(DesignRecord):
    tag: Literal["upsert_interaction"]
    local_key: Annotated[str, Field(min_length=1, max_length=48, pattern=r"^[a-z][a-z0-9_-]*$")]
    existing_ref: DesignRef | None = None
    name: Annotated[str, Field(min_length=1, max_length=200)]
    initiator_ref: DesignRef
    receiver_ref: DesignRef
    interface_ref: Annotated[str, Field(min_length=1, max_length=48)]
    mode: DesignText
    flow_refs: Annotated[
        tuple[DesignRef, ...],
        Field(
            max_length=16,
            description="Add direct/reverse endpoint-pair links; retain existing links.",
        ),
    ]
    evidence: Annotated[tuple[DesignCitation, ...], Field(min_length=1, max_length=16)]


type InteractionOperationChoice = Annotated[
    InterfaceOperation | InteractionOperation, Field(discriminator="tag")
]


class DesignExceptionUse(DesignRecord):
    rule_ref: DesignRef
    exception_id: UUID
    scope_refs: Annotated[tuple[DesignRef, ...], Field(min_length=1, max_length=8)]
    source_ref: DesignRef
    quote: DesignText


class DesignInteractionProposal(DesignRecord):
    tag: Literal["propose_interactions"]
    exception_uses: Annotated[tuple[DesignExceptionUse, ...], Field(max_length=8)] = Field(
        default_factory=tuple
    )
    requirement_ref: DesignRef
    operations: Annotated[tuple[InteractionOperationChoice, ...], Field(min_length=1, max_length=4)]
    rationale: DesignClaim
    alternative: DesignAlternative
    unknown_conditions: Annotated[tuple[DesignText, ...], Field(max_length=10)]


class InteractionDesignResponse(DesignRecord):
    @classmethod
    def model_json_schema(
        cls,
        by_alias: bool | None = None,
        ref_template: str = "#/$defs/{model}",
        schema_generator: type[GenerateJsonSchema] = GenerateJsonSchema,
        mode: JsonSchemaMode = "validation",
        *,
        union_format: Literal["any_of", "primitive_type_array"] = "any_of",
    ) -> dict[str, JsonValue]:
        schema: dict[str, JsonValue] = TypeAdapter(dict[str, JsonValue]).validate_python(
            super().model_json_schema(
                by_alias, ref_template, schema_generator, mode, union_format=union_format
            )
        )
        definitions: JsonValue = schema.get("$defs")
        omit_schema_titles(definitions)
        return schema

    result: Annotated[DesignInteractionProposal | DesignNeedsInput, Field(discriminator="tag")]


class DesignResponse(DesignRecord):
    result: Annotated[
        DesignProposal | DesignDataProposal | DesignInteractionProposal | DesignNeedsInput,
        Field(discriminator="tag"),
    ]


class ComponentDesignResponse(DesignRecord):
    result: Annotated[DesignProposal | DesignNeedsInput, Field(discriminator="tag")]


class DataDesignResponse(DesignRecord):
    result: Annotated[DesignDataProposal | DesignNeedsInput, Field(discriminator="tag")]


def omit_schema_titles(value: JsonValue) -> None:
    """Display-only titles are unnecessary in this bounded native response schema."""
    if isinstance(value, dict):
        value.pop("title", None)
        value.pop("default", None)
        for item in value.values():
            omit_schema_titles(item)
    elif isinstance(value, list):
        for item in value:
            omit_schema_titles(item)
