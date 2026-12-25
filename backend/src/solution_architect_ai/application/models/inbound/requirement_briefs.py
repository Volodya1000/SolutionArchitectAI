from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from solution_architect_ai.application.models.dto import DTO

type BriefText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)
]


class BriefBasis(DTO):
    fingerprint: str = Field(pattern=r"^[a-f0-9]{64}$")
    revision: int = Field(ge=0)


class RequirementBrief(BriefBasis):
    requirement_id: UUID
    suggestion: str | None
    # Revision zero means no choice yet. A subsequent null restores the original.
    selected_text: str | None


class ChooseBrief(BriefBasis):
    text: BriefText | None


class BriefMismatch(DTO):
    reason: Literal["not_shorter", "conditions_changed"]
    terms: list[str]


class ProposedBrief(DTO):
    text: BriefText
