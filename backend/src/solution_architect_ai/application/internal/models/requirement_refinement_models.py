from solution_architect_ai.application.internal.models.answer_review_models import CandidateEvidence
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.requirement_refinement import (
    RefinementBasis,
    RefinementContent,
    RefinementEvent,
)


class RefinementInput(DTO):
    basis: RefinementBasis
    messages: list[MessageView]
    history: list[RefinementEvent]


class RefinementCandidate(CandidateEvidence):
    content: RefinementContent
