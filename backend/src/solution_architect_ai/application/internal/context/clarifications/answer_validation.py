from uuid import UUID

from solution_architect_ai.application.errors.clarification_errors import (
    ClarificationConflict as Conflict,
)
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    SourceVersion,
)


def check_answer_revision(question: ClarificationQuestion, command: AnswerClarification) -> None:
    replacement: bool = (
        question.status == "assumed"
        and question.mandatory_conflict is not None
        and command.kind == "answer"
    )
    if question.revision != command.expected_question_revision or (
        question.status != "open" and not replacement
    ):
        raise Conflict("stale_question_revision")


def check_sources(question: ClarificationQuestion, sources: list[SourceVersion]) -> None:
    expected: set[tuple[UUID | None, str | None]] = {
        (source.version_id, source.sha256) for source in question.sources
    }
    if {(source.version_id, source.sha256) for source in sources} != expected:
        raise Conflict("source_versions_changed")


def require_clarification_writer(actor: ActorContext) -> None:
    if not actor.can_write:
        raise PermissionDenied("permission_denied")
