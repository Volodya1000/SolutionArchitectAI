from typing import Protocol

from pydantic import BaseModel

from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)


class StructuredModel(Protocol):
    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]: ...


class ResponseDecoder(Protocol):
    def decode[T: BaseModel](self, response: StructuredResponse[T], schema: type[T]) -> T: ...
