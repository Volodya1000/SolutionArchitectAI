"""User-visible contents of a first review and the limited edits allowed before acceptance."""

from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, StrictBool, StringConstraints, model_validator

from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.application.models.inbound.task_models import GitSha

type LocalKey = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,47}$")]
type Description = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1800)
]
type Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
type Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class FirstDesignBasis(ImmutableDTO):
    run_id: UUID
    cycle: int
    resume_version: int
    digest: Digest
    namespace: UUID
    title: str


class DesignRecord(ImmutableDTO):
    @model_validator(mode="before")
    @classmethod
    def immutable_arrays(cls, value: object) -> object:
        if isinstance(value, dict):
            return {
                key: tuple(item) if isinstance(item, list) else item for key, item in value.items()
            }
        return value


class DesignItem(DesignRecord):
    key: LocalKey
    name: Name
    purpose: Description
    refs: Annotated[
        tuple[Annotated[str, StringConstraints(pattern=r"^[RA][1-9][0-9]*$")], ...],
        Field(min_length=1, max_length=60),
    ]


class Participant(DesignItem):
    kind: Literal["component", "external", "actor"]
    origin: Literal["proposed_new", "documented_existing", "unconfirmed_external"]
    existence_quote: Description | None


class DesignData(DesignItem):
    owner: LocalKey
    storage: LocalKey | None


class DesignCall(DesignItem):
    caller: LocalKey
    target: LocalKey


class Transfer(DesignItem):
    source: LocalKey
    target: LocalKey
    data: Annotated[tuple[LocalKey, ...], Field(min_length=1, max_length=40)]
    access: Literal["read", "write", "read_write", "not_applicable"]


class DesignFlow(Transfer):
    call: LocalKey | None


class ProjectAssumption(DesignRecord):
    text: Description
    responsible: Name
    verify: Description
    risk: Description
    mitigation: Description
    depends_on: Annotated[tuple[LocalKey, ...], Field(min_length=1, max_length=160)]


class DesignBoundary(DesignRecord):
    tag: Literal["propose_initial_architecture"]
    system: DesignItem
    exclusions: Description
    rationale: Description
    alternative: Description
    consequences: Description
    constraints: Annotated[tuple[Description, ...], Field(min_length=1, max_length=60)]
    unknowns: Annotated[tuple[Description, ...], Field(max_length=30)]
    participants: Annotated[tuple[Participant, ...], Field(min_length=2, max_length=40)]
    datasets: Annotated[tuple[DesignData, ...], Field(min_length=1, max_length=40)]


class FirstDesign(DesignBoundary):
    calls: Annotated[tuple[DesignCall, ...], Field(min_length=1, max_length=40)]
    flows: Annotated[tuple[DesignFlow, ...], Field(min_length=1, max_length=40)]
    assumptions: Annotated[tuple[ProjectAssumption, ...], Field(max_length=12)]

    def items(self) -> tuple[DesignItem, ...]:
        return (self.system, *self.participants, *self.datasets, *self.calls, *self.flows)


class ItemEdit(ImmutableDTO):
    key: LocalKey
    name: Name
    purpose: Description


class FirstSelection(ImmutableDTO):
    parent_id: UUID
    review_digest: Digest
    keep: Annotated[tuple[LocalKey, ...], Field(min_length=1, max_length=161)]
    edits: Annotated[tuple[ItemEdit, ...], Field(max_length=161)]
    consent: Annotated[tuple[StrictBool, ...], Field(max_length=12)]


class StartFirstDesign(ImmutableDTO):
    design_scope: Literal["initial_architecture"]
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=1)]
    expected_digest: Digest
    expected_base_head: GitSha
    expected_observed_head: GitSha
    analysis_digest: Digest
    confirm_evidence: StrictBool
    selection: FirstSelection | None = None

    @property
    def parent_proposal_id(self) -> UUID | None:
        return self.selection.parent_id if self.selection else None

    @property
    def request_text(self) -> str:
        return (
            "Выбор состава первого проекта"
            if self.selection
            else "Первый проект по принятому анализу"
        )

    @model_validator(mode="after")
    def confirmed(self) -> Self:
        if not self.confirm_evidence:
            raise ValueError("Confirm the accepted analysis")
        return self


class FirstReview(ImmutableDTO):
    design: FirstDesign
    selection: FirstSelection | None
    edited: tuple[LocalKey, ...]
    author_id: UUID

    @property
    def needs_consent(self) -> bool:
        return bool(self.design.assumptions) and self.selection is None


class DialogueEdit(DesignRecord):
    key: LocalKey
    purpose: Description
    refs: Annotated[
        tuple[Annotated[str, StringConstraints(pattern=r"^[RA][1-9][0-9]*$")], ...],
        Field(min_length=1, max_length=60),
    ]
    transient: StrictBool = False
    message: Name | None = None
    extra_data: tuple[LocalKey, ...] = ()


class DialogueReasoning(DesignRecord):
    rationale: Description
    alternative: Description
    consequences: Description
    unknowns: Annotated[tuple[Description, ...], Field(max_length=12)]
    assumptions: Annotated[tuple[Description, ...], Field(max_length=8)]


class DialogueAdjustment(DialogueReasoning):
    review_digest: Digest
    edits: Annotated[tuple[DialogueEdit, ...], Field(min_length=1, max_length=60)]


class DialogueOption(DesignRecord):
    key: str
    label: str


class DialogueLine(DesignItem):
    included: bool
    kind: Literal["flow", "call", "dataset", "participant"]
    transient: bool
    data: tuple[str, ...]


class DialoguePlan(DialogueReasoning):
    items: tuple[DialogueLine, ...]
    grounds: tuple[DialogueOption, ...]
    datasets: tuple[DialogueOption, ...]


class StartDialogue(ImmutableDTO):
    design_scope: Literal["architecture_dialogue"]
    operation_id: UUID
    expected_version: Annotated[int, Field(ge=1)]
    expected_digest: Digest
    expected_base_head: GitSha
    expected_observed_head: GitSha
    analysis_digest: Digest
    view_id: UUID
    subject_id: UUID
    projection: Literal["data", "interactions"]
    intent: Literal["explain", "change"]
    adjustment: DialogueAdjustment | None = Field(
        default=None, exclude_if=lambda value: value is None
    )
    request_text: Description
    confirm_evidence: Literal[True]
    parent_proposal_id: UUID | None = None

    @property
    def focus(self) -> tuple[UUID, UUID, str]:
        return self.view_id, self.subject_id, self.projection
