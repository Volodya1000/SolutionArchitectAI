from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

from solution_architect_ai.application.services.answer_review_service import AnswerReviewService
from solution_architect_ai.application.services.brd_addendum_service import BrdAddendumService
from solution_architect_ai.application.services.chat_service import ChatService
from solution_architect_ai.application.services.clarification_service import ClarificationService
from solution_architect_ai.application.services.discussion_service import DiscussionService
from solution_architect_ai.application.services.document_service import DocumentService
from solution_architect_ai.application.services.extraction_retry_service import (
    ExtractionRetryService,
)
from solution_architect_ai.application.services.requirement_brief_service import (
    RequirementBriefService,
)
from solution_architect_ai.application.services.requirement_refinement_service import (
    RequirementRefinementService,
)
from solution_architect_ai.application.services.requirements_extraction_service import (
    RequirementsExtractionService,
)


@dataclass(frozen=True)
class TaskConversationServices:
    chat: ChatService
    documents: DocumentService
    extractions: RequirementsExtractionService
    clarifications: ClarificationService
    discussions: DiscussionService
    addendums: BrdAddendumService
    extraction_retries: ExtractionRetryService
    requirement_refinements: RequirementRefinementService
    answer_reviews: AnswerReviewService
    requirement_briefs: RequirementBriefService


class TaskConversationFactory(Protocol):
    async def for_task(self, task_id: UUID, *, write: bool = False) -> TaskConversationServices: ...
