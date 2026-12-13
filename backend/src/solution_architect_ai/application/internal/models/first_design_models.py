from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignRecord,
    DesignText,
)
from solution_architect_ai.application.models.inbound.first_design import (
    DesignBoundary,
    DesignCall,
    DesignFlow,
    DesignItem,
    FirstDesign,
    ProjectAssumption,
    Transfer,
)


class FirstDesignQuestion(DesignRecord):
    tag: Literal["needs_input"]
    question: DesignText
    gap: DesignText
    dependent_decision: DesignText


class Initiation(DesignItem):
    initiator: Literal["source", "target"]


class Exchange(Transfer):
    invocation: Initiation | None

    def flow(self) -> DesignFlow:
        return DesignFlow.model_validate(
            self.model_dump(exclude={"invocation"})
            | {"call": self.invocation.key if self.invocation else None}
        )

    def operation(self) -> DesignCall | None:
        if not self.invocation:
            return None
        forward: bool = self.invocation.initiator == "source"
        return DesignCall(
            key=self.invocation.key,
            name=self.invocation.name,
            purpose=self.invocation.purpose,
            refs=self.invocation.refs,
            caller=self.source if forward else self.target,
            target=self.target if forward else self.source,
        )


class DesignPacket(DesignBoundary):
    exchanges: Annotated[tuple[Exchange, ...], Field(min_length=1, max_length=40)]
    assumptions: Annotated[tuple[ProjectAssumption, ...], Field(max_length=12)]

    @model_validator(mode="after")
    def has_invocation(self) -> Self:
        if not any(item.invocation for item in self.exchanges):
            raise ValueError("At least one exchange requires an explicit initiator")
        return self

    def design(self) -> FirstDesign:
        return FirstDesign.model_validate(
            self.model_dump(exclude={"exchanges"})
            | {
                "flows": tuple(x.flow() for x in self.exchanges),
                "calls": tuple(call for x in self.exchanges if (call := x.operation()) is not None),
            }
        )


class FirstDesignResponse(DesignRecord):
    result: DesignPacket | FirstDesignQuestion

    def unpack(self) -> FirstDesign | FirstDesignQuestion:
        if isinstance(self.result, DesignPacket):
            return self.result.design()
        return self.result
