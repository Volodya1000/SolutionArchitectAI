from collections.abc import Mapping
from copy import deepcopy
from typing import TYPE_CHECKING, ClassVar, Self

from pydantic import ConfigDict

from solution_architect_ai.application.models.inbound.chat_dto import DTO


def _validated_construct[ModelT: DTO](
    cls: type[ModelT], _fields_set: set[str] | None = None, **values: object
) -> ModelT:
    return cls.model_validate(values)


class ImmutableDTO(DTO):
    """Completed values validate every update, including Pydantic's copy API."""

    model_config: ClassVar[ConfigDict] = ConfigDict(frozen=True, revalidate_instances="always")

    if not TYPE_CHECKING:
        # Pydantic's plugin generates the typed constructor signature. The runtime
        # descriptor uses the separately type-checked validator above.
        model_construct = classmethod(_validated_construct)

    def model_copy(self, *, update: Mapping[str, object] | None = None, deep: bool = False) -> Self:
        # Validation reconstructs nested values; no unchecked copy is exposed to callers.
        payload: dict[str, object] = self.model_dump(round_trip=True) | dict(update or {})
        return type(self).model_validate(deepcopy(payload) if deep else payload)

    def copy(
        self,
        *,
        include: object = None,
        exclude: object = None,
        update: Mapping[str, object] | None = None,
        deep: bool = False,
    ) -> Self:
        if include is not None or exclude is not None:
            raise ValueError("Partial copies cannot preserve a validated value's required fields")
        return self.model_copy(update=update, deep=deep)
