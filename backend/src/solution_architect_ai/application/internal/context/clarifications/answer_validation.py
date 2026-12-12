from uuid import UUID

from solution_architect_ai.application.errors.clarification_errors import (
    ClarificationConflict as Conflict,
)
from solution_architect_ai.application.errors.clarification_errors import PermissionDenied
from solution_architect_ai.application.internal.context.actor_context import ActorContext
from solution_architect_ai.application.internal.context.clarifications.mandatory_conflict_questions import (
    uncovered_conflicts,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    ClarificationView,
    ResumeRun,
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


def check_resume(view: ClarificationView, command: ResumeRun) -> None:
    if any(question.blocks_completion for question in view.questions) or uncovered_conflicts(
        view.conflict_assessments, view.questions
    ):
        raise Conflict("blocking_questions_open")
    if command.question_revisions != {
        question.id: question.revision for question in view.questions
    }:
        raise Conflict("stale_question_revision")
    expected: set[tuple[UUID | None, str | None]] = {
        (source.version_id, source.sha256)
        for question in view.questions
        for source in question.sources
    }
    if expected != {(source.version_id, source.sha256) for source in command.source_versions}:
        raise Conflict("source_versions_changed")
