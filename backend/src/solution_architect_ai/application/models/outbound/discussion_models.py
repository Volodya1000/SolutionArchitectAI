from pydantic import Field

from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.clarification_models import ClarificationView
from solution_architect_ai.application.models.inbound.discussion_models import DiscussionView
from solution_architect_ai.application.models.inbound.extraction_models import SourceRef


class DiscussionBinding(DTO):
    view: DiscussionView
    sources: list[SourceRef]
    candidate_sources: list[SourceRef] = Field(default_factory=list)
    pinned: ClarificationView | None = None
