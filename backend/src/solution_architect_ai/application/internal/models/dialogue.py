"""The model can name local keys, never IDs, patches or source links."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from solution_architect_ai.application.internal.models.first_design_models import (
    FirstDesignQuestion,
)
from solution_architect_ai.application.models.inbound.first_design import (
    Description,
    DesignCall,
    DesignData,
    DesignFlow,
    DesignItem,
    DesignRecord,
)


class Explanation(DesignRecord):
    tag: Literal["explain"]
    answer: Description
    limitation: Description
    refs: Annotated[
        tuple[Annotated[str, Field(pattern=r"^[RA][1-9][0-9]*$")], ...],
        Field(min_length=1, max_length=12),
    ]


class FlowEdit(DesignFlow):
    readiness: Description | None


class Change(DesignRecord):
    tag: Literal["change"]
    rationale: Description
    alternative: Description
    consequences: Description
    unknowns: Annotated[tuple[Description, ...], Field(max_length=12)]
    assumptions: Annotated[tuple[Description, ...], Field(max_length=8)]
    participants: Annotated[tuple[DesignItem, ...], Field(max_length=6)]
    datasets: Annotated[tuple[DesignData, ...], Field(max_length=12)]
    calls: Annotated[tuple[DesignCall, ...], Field(max_length=12)]
    flows: Annotated[tuple[FlowEdit, ...], Field(max_length=16)]

    def items(self) -> tuple[DesignItem, ...]:
        return (*self.participants, *self.datasets, *self.calls, *self.flows)

    def links(self) -> tuple[DesignCall | FlowEdit, ...]:
        return (*self.calls, *self.flows)

    def references(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(r for i in self.items() for r in i.refs))


class ExplanationResponse(DesignRecord):
    result: Annotated[Explanation | FirstDesignQuestion, Field(discriminator="tag")]


class ChangeResponse(DesignRecord):
    result: Annotated[Change | FirstDesignQuestion, Field(discriminator="tag")]


class DialogueResponse(DesignRecord):
    result: Annotated[Explanation | Change | FirstDesignQuestion, Field(discriminator="tag")]


class DialogueReview(DialogueResponse):
    """Server-only attribution. Omit absent metadata to reproduce earlier review digests."""

    authors: dict[str, UUID] = Field(default_factory=dict, exclude_if=lambda authors: not authors)
    decision_author: UUID | None = Field(default=None, exclude_if=lambda author: author is None)
