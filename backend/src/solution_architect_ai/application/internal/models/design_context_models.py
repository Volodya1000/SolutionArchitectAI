from dataclasses import dataclass, field
from enum import StrEnum
from hashlib import sha256
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.models.inbound.diagram_models import DiagramSource
from solution_architect_ai.application.models.inbound.discussion_basis import DiscussionBasis
from solution_architect_ai.application.models.inbound.proposal_models import ProposalStatus
from solution_architect_ai.application.models.inbound.sketch_graph_models import SketchGraph
from solution_architect_ai.domain.architecture.analysis import AnalysisSourceVersion
from solution_architect_ai.domain.architecture.common import EntityRevision, SubjectRef
from solution_architect_ai.domain.architecture.model import ArchitectureModel
from solution_architect_ai.domain.architecture.requirements import SourcePin
from solution_architect_ai.domain.immutability import require_immutable


class DesignAliasPrefix(StrEnum):
    REQUIREMENT = "R"
    RULE = "L"
    OBJECT = "C"
    DECISION = "D"
    RELATIONSHIP = "E"
    VIEW = "V"
    SOURCE = "S"
    QUESTION = "Q"
    ANSWER = "A"
    RISK = "K"


@dataclass(frozen=True)
class DesignAnalysisRef:
    kind: Literal["question", "answer", "risk"]
    id: UUID
    revision: int
    run_id: UUID
    cycle: int
    question_id: UUID | None = None
    question_revision: int | None = None
    decision_id: UUID | None = None
    source_versions: tuple[AnalysisSourceVersion, ...] = ()


@dataclass(frozen=True)
class DesignAlias:
    alias: str
    ref: SubjectRef
    text: str
    pins: tuple[SourcePin, ...] = ()
    roles: tuple[str, ...] = ()
    analysis_ref: DesignAnalysisRef | None = None
    source_ids: Annotated[tuple[UUID, ...], Field(exclude_if=lambda value: not value)] = ()


@dataclass(frozen=True)
class PreviousReference:
    description: str
    current_alias: str | None


@dataclass(frozen=True)
class PreviousChoice:
    tag: Literal["reuse_component", "create_internal_component"]
    component: PreviousReference
    owner: PreviousReference | None = None
    responsibility: str | None = None
    necessity: str | None = None


@dataclass(frozen=True)
class PreviousGround:
    reference: PreviousReference
    quote: str


@dataclass(frozen=True)
class PreviousChange:
    path: str
    before: str | None
    after: str | None


@dataclass(frozen=True)
class PreviousProposal:
    status: ProposalStatus
    architect_comment: str
    choice: PreviousChoice | None
    rationale: str | None
    alternative: str | None
    question: str | None
    grounds: tuple[PreviousGround, ...]
    changes: tuple[PreviousChange, ...]


@dataclass(frozen=True)
class ContextSnapshotIdentity:
    manifest_json: str
    digest: str = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "digest", sha256(self.manifest_json.encode()).hexdigest())


@dataclass(frozen=True)
# Frozen manifest keeps the compatible per-scope subject pins explicit.
class DesignContext:  # pylint: disable=too-many-instance-attributes
    model: ArchitectureModel
    requirement_ref: EntityRevision
    view_id: UUID
    request_text: str
    feedback: str | None
    aliases: tuple[DesignAlias, ...]
    manifest_json: str
    input_digest: str
    coverage: tuple[str, ...]
    previous_proposal: PreviousProposal | None = None
    discussion: DiscussionBasis | None = None
    design_scope: Literal["component_responsibility", "data_flows", "interactions"] = (
        "component_responsibility"
    )
    data_subject_id: UUID | None = None
    interaction_subject_id: UUID | None = None

    def __post_init__(self) -> None:
        require_immutable(self)
        if ContextSnapshotIdentity(self.manifest_json).digest != self.input_digest:
            raise ValueError("Context digest differs from its immutable manifest")
        if self.data_subject_id is not None and self.design_scope != "data_flows":
            raise ValueError("Data selection requires data_flows scope")
        if self.interaction_subject_id is not None and self.design_scope != "interactions":
            raise ValueError("Interaction selection requires interactions scope")


@dataclass(frozen=True)
class ProposalSketchContext:
    sketch_id: UUID
    parent_sketch_id: UUID | None
    version: int
    source: DiagramSource
    model_digest: str
    graph: SketchGraph
