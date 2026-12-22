from solution_architect_ai.domain.architecture.model import ArchitectureObject, Attribute


def responsibility_facts(value: ArchitectureObject) -> tuple[str, ...]:
    responsibilities: list[str] = list(value.provenance.basis)
    attribute: Attribute
    for attribute in value.attributes:
        if attribute.name in {"responsibility", "responsibilities"}:
            if isinstance(attribute.value, str):
                responsibilities.append(attribute.value)
            elif isinstance(attribute.value, tuple):
                responsibilities.extend(attribute.value)
    return tuple(responsibilities)
