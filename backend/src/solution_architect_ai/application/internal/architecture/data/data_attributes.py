"""Canonical data property names and explicit compatibility with documentary snapshots."""

from typing import Final

from solution_architect_ai.domain.architecture.model import Attribute

ATTRIBUTE_ALIASES: Final[dict[str, tuple[str, ...]]] = {
    "periodicity": ("периодичность", "когда"),
    "readiness": ("готовность", "условие_готовности"),
    "classification": ("классификация",),
    "retention_period": ("срок_хранения", "срок_хранения_продаж"),
    "transfer_window": ("окно_передачи",),
    "storage_description": ("хранение",),
    "composition": ("состав",),
}


def attribute_text(attributes: tuple[Attribute, ...], name: str) -> str | None:
    key: str
    for key in (name, *ATTRIBUTE_ALIASES.get(name, ())):
        values: tuple[str, ...] = tuple(
            ", ".join(item.value) if isinstance(item.value, tuple) else str(item.value)
            for item in attributes
            if item.name == key and item.value is not None
        )
        if values:
            return "; ".join(values)
    return None


def merged_attributes(
    previous: tuple[Attribute, ...], values: dict[str, str | None]
) -> tuple[Attribute, ...]:
    targeted: set[str] = {
        alias for key in values for alias in (key, *ATTRIBUTE_ALIASES.get(key, ()))
    }
    return (
        *(item for item in previous if item.name not in targeted),
        *(Attribute(key, value) for key, value in values.items() if value is not None),
    )
