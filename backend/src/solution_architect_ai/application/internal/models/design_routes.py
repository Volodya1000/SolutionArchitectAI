"""One operation in call order. Derive the payload direction on every leg."""

from itertools import pairwise
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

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
    FirstDesign,
    LocalKey,
    Name,
    Participant,
    ProjectAssumption,
)


class Route(DesignItem):
    call_path: Annotated[tuple[LocalKey, ...], Field(min_length=2, max_length=40)]
    operation: Literal["read", "write", "read_write", "push"]
    data: Annotated[tuple[LocalKey, ...], Field(min_length=1, max_length=40)]
    query_inputs: Annotated[tuple[LocalKey, ...], Field(max_length=40)]
    invocation: DesignItem | None

    @model_validator(mode="after")
    def check_operation(self) -> Self:
        if self.invocation is None and self.operation != "push":
            raise ValueError("Only a push may omit its call")
        if self.query_inputs and (
            self.operation != "read" or set(self.query_inputs) & set(self.data)
        ):
            raise ValueError("Query inputs must be separate from returned data")
        if len(set(self.call_path)) != len(self.call_path):
            raise ValueError("Repeated participant in call path")
        return self

    def add_call(
        self, calls: list[DesignCall], caller: str, provider: str, suffix: str, label: str
    ) -> str | None:
        call: str | None = None
        if self.invocation:
            call = self.invocation.key + suffix
            calls.append(
                DesignCall(
                    key=call,
                    name=self.invocation.name + label,
                    purpose=self.invocation.purpose,
                    refs=self.invocation.refs,
                    caller=caller,
                    target=provider,
                )
            )
        return call

    def expand(self, calls: list[DesignCall], flows: list[DesignFlow]) -> None:
        read: bool = self.operation == "read"
        access: Literal["read", "write", "read_write", "not_applicable"] = (
            "not_applicable" if self.operation == "push" else self.operation
        )
        caller: str
        provider: str
        for index, (caller, provider) in enumerate(pairwise(self.call_path), 1):
            suffix: str = f"_{index}" if index > 1 else ""
            label: str = f" ({index})" if len(self.call_path) > 2 else ""
            call: str | None = self.add_call(calls, caller, provider, suffix, label)
            if self.query_inputs:
                flows.append(
                    DesignFlow(
                        key=self.key + "_in" + suffix,
                        name=f"{self.name} →{label}",
                        purpose=self.purpose,
                        refs=self.refs,
                        source=caller,
                        target=provider,
                        data=self.query_inputs,
                        access="not_applicable",
                        call=call,
                    )
                )
            flows.append(
                DesignFlow(
                    key=self.key + suffix,
                    name=self.name + label,
                    purpose=self.purpose,
                    refs=self.refs,
                    source=provider if read else caller,
                    target=caller if read else provider,
                    data=self.data,
                    access=access,
                    call=call,
                )
            )


class LogicalData(DesignData):
    specified_fields: Annotated[tuple[Name, ...], Field(max_length=60)]

    def dataset(self) -> DesignData:
        fields: str = f"({', '.join(self.specified_fields)})"
        append_fields: bool = bool(self.specified_fields) and fields not in self.purpose
        return DesignData(
            key=self.key,
            name=self.name,
            refs=self.refs,
            owner=self.owner,
            storage=self.storage,
            purpose=f"{self.purpose} {fields}" if append_fields else self.purpose,
        )


class Enforcement(DesignRecord):
    rule: Description
    observable_effect: Description


class Alternative(DesignRecord):
    compliant_mechanism: Description
    tradeoff_and_switch_condition: Description


class NoAlternative(DesignRecord):
    reason_no_compliant_option: Description


def expand_dependencies(
    item: ProjectAssumption, expansions: dict[str, tuple[str, ...]]
) -> ProjectAssumption:
    # A route and its invocation may explicitly support the same assumption.
    if len(set(item.depends_on)) != len(item.depends_on):
        raise ValueError("Duplicate assumption dependency")
    keys: tuple[str, ...] = tuple(
        dict.fromkeys(
            key for source in item.depends_on for key in expansions.get(source, (source,))
        )
    )
    return item.model_copy(update={"depends_on": keys})


class RoutedPacket(DesignRecord):
    tag: Literal["propose_initial_architecture"]
    system: DesignItem
    exclusions: Description
    rationale: Description
    alternative: Alternative | NoAlternative
    consequences: Description
    constraints: Annotated[tuple[Enforcement, ...], Field(min_length=1, max_length=60)]
    unknowns: Annotated[tuple[Description, ...], Field(max_length=30)]
    participants: Annotated[tuple[Participant, ...], Field(min_length=2, max_length=40)]
    datasets: Annotated[tuple[LogicalData, ...], Field(min_length=1, max_length=40)]
    routes: Annotated[tuple[Route, ...], Field(min_length=1, max_length=40)]
    assumptions: Annotated[tuple[ProjectAssumption, ...], Field(max_length=12)]

    def design(self) -> FirstDesign:
        calls: list[DesignCall] = []
        flows: list[DesignFlow] = []
        expansions: dict[str, tuple[str, ...]] = {}
        for route in self.routes:
            call_start, flow_start = len(calls), len(flows)
            route.expand(calls, flows)
            invoked: tuple[str, ...] = tuple(c.key for c in calls[call_start:])
            expansions[route.key] = (*[f.key for f in flows[flow_start:]], *invoked)
            if route.invocation:
                expansions[route.invocation.key] = invoked
        return FirstDesign(
            tag=self.tag,
            system=self.system,
            exclusions=self.exclusions,
            rationale=self.rationale,
            alternative=(
                f"{self.alternative.compliant_mechanism} — {self.alternative.tradeoff_and_switch_condition}"
                if isinstance(self.alternative, Alternative)
                else self.alternative.reason_no_compliant_option
            ),
            consequences=self.consequences,
            constraints=tuple(
                f"{entry.rule} — {entry.observable_effect}" for entry in self.constraints
            ),
            unknowns=self.unknowns,
            participants=self.participants,
            datasets=tuple(item.dataset() for item in self.datasets),
            calls=tuple(calls),
            flows=tuple(flows),
            assumptions=tuple(expand_dependencies(item, expansions) for item in self.assumptions),
        )

    @model_validator(mode="after")
    def check_expanded_limits(self) -> Self:
        # Generated suffixes, combined descriptions and hop counts share public DTO bounds.
        self.design()
        return self


class RoutedResponse(DesignRecord):
    result: RoutedPacket | FirstDesignQuestion

    def unpack(self) -> FirstDesign | FirstDesignQuestion:
        return self.result.design() if isinstance(self.result, RoutedPacket) else self.result
