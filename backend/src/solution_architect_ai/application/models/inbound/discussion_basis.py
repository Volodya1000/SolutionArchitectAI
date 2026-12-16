from typing import Annotated, Self
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from solution_architect_ai.application.models.inbound.brd_addendum_models import (
    AddendumDecisionPin,
    BrdAddendumView,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    DecisionResult,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.immutable_dto import ImmutableDTO
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RequirementRefinement,
)


class DiscussionSelection(ImmutableDTO):
    refinement_id: UUID
    revision: Annotated[int, Field(ge=1)]
    run_id: UUID
    requirement_id: UUID
    decisions: Annotated[tuple[AddendumDecisionPin, ...], Field(max_length=100)] = ()
    addendum_id: UUID | None = None
    addendum_sha256: Annotated[str, StringConstraints(pattern="^[0-9a-f]{64}$")] | None = None

    @model_validator(mode="after")
    def validate_selection(self) -> Self:
        if (self.addendum_id is None) != (self.addendum_sha256 is None):
            raise ValueError("An addendum requires both its ID and SHA-256")
        if len({pin.decision_id for pin in self.decisions}) != len(self.decisions):
            raise ValueError("Duplicate discussion decisions")
        return self


class DiscussionBasis(ImmutableDTO):
    selection: DiscussionSelection
    refinement: RequirementRefinement
    decisions: tuple[DecisionResult, ...]
    addendum: BrdAddendumView | None
    source_versions: tuple[SourceVersion, ...] = ()
