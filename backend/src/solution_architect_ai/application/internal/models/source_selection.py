from typing import Annotated

from pydantic import Field

from solution_architect_ai.application.models.outbound.evidence_models import Content

type SourceIdentifiers = Annotated[list[Content], Field(min_length=1, max_length=20)]
