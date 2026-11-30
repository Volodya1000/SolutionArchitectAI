from typing import Annotated

from pydantic import StringConstraints

from solution_architect_ai.application.models.inbound.chat_dto import DTO

type Content = Annotated[str, StringConstraints(min_length=1, max_length=8000)]


class Evidence(DTO):
    fragment_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    quote: Content
