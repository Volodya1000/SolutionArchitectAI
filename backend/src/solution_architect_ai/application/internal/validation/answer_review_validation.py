from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import DiscussionStateConflict
from solution_architect_ai.application.internal.models.answer_review_models import (
    UNSUPPORTED_REVIEW_INTENTS,
    AnswerCandidate,
    AssumptionCandidate,
    CandidateEvidence,
    MessageEvidence,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AssumptionContent,
    PrepareAssumption,
)
from solution_architect_ai.application.models.inbound.chat_dto import MessageView
from solution_architect_ai.application.models.inbound.clarification_models import (
    NewRemainder,
    RetainedRemainder,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.domain.messages import MessageRole


def validate_references(
    candidate: CandidateEvidence, support: str | None, context: ReviewContext, code: str
) -> None:
    if support is None or not candidate.references:
        raise DiscussionStateConflict(code)
    messages: dict[UUID, MessageView] = {m.id: m for m in context.messages}
    if any(not exact_user_quote(ref, messages) for ref in candidate.references):
        raise DiscussionStateConflict(code + "_quote")
    validate_latest_message(candidate, support, context, code)
    # This proves provenance only. The model evaluates meaning against the full conversation.
    if candidate.intent in UNSUPPORTED_REVIEW_INTENTS:
        raise DiscussionStateConflict(code + "_intent")


def validate_answer(candidate: AnswerCandidate, context: ReviewContext) -> AnswerCandidate:
    if candidate.kind != "clarify":
        if candidate.intent == "objection":
            raise DiscussionStateConflict("answer_support_missing")
        validate_references(candidate, candidate.support, context, "answer_support_missing")
    return candidate


def validate_assumption(
    candidate: AssumptionCandidate, context: ReviewContext, command: PrepareAssumption
) -> AssumptionCandidate:
    if candidate.kind == "clarify":
        return candidate
    validate_references(candidate, candidate.support, context, "assumption_support_missing")
    quotes: list[str] = [ref.quote for ref in candidate.references]
    if candidate.assumption is not None:
        if candidate.intent == "objection" or command.purpose not in {"accept", "replace"}:
            raise DiscussionStateConflict("assumption_support_missing")
        validate_content(candidate.assumption, quotes, context, command)
    validate_verification(candidate, quotes, command)
    return candidate


def validate_verification(
    candidate: AssumptionCandidate, quotes: list[str], command: PrepareAssumption
) -> None:
    contradicts_purpose: bool = candidate.intent == "objection" and command.purpose != "refute"
    if candidate.verification is not None and (
        contradicts_purpose
        or command.purpose not in {"confirm", "refute"}
        or candidate.verification.resolution
        != ("confirm" if command.purpose == "confirm" else "reject")
        or not any(candidate.verification.evidence in quote for quote in quotes)
    ):
        raise DiscussionStateConflict("verification_evidence_missing")


def exact_user_quote(reference: MessageEvidence, messages: dict[UUID, MessageView]) -> bool:
    message: MessageView | None = messages.get(reference.message_id)
    return (
        message is not None
        and message.role == MessageRole.USER
        and reference.quote in message.content
    )


def validate_latest_message(
    candidate: CandidateEvidence, support: str, context: ReviewContext, code: str
) -> None:
    latest_user: MessageView | None = next(
        (m for m in reversed(context.messages) if m.role == MessageRole.USER), None
    )
    if latest_user is None or not any(
        ref.message_id == latest_user.id and support in ref.quote for ref in candidate.references
    ):
        raise DiscussionStateConflict(code + "_latest")


def validate_retained_question(
    remainder: RetainedRemainder, context: ReviewContext, command: PrepareAssumption
) -> None:
    # Only replacements can address an existing open child. The write transaction
    # independently locks and checks the live revision and decision lineage.
    if command.purpose != "replace" or not context.pinned.questions:
        raise DiscussionStateConflict("assumption_support_missing")
    target: UUID = context.pinned.questions[0].id
    if not any(
        question.id == remainder.question_id
        and question.revision == remainder.expected_revision
        and question.parent_question_id == target
        and question.status == "open"
        for question in context.pinned.questions[1:]
    ):
        raise DiscussionStateConflict("assumption_support_missing")


def validate_content(
    content: AssumptionContent,
    quotes: list[str],
    context: ReviewContext,
    command: PrepareAssumption,
) -> None:
    if not any(content.assumption.responsible in quote for quote in quotes):
        raise DiscussionStateConflict("assumption_support_missing_owner")
    remainder: NewRemainder | RetainedRemainder | None = content.remainder
    if isinstance(remainder, RetainedRemainder):
        validate_retained_question(remainder, context, command)
        return
    new_text: str | None = remainder.text if remainder else content.open_remainder
    if new_text and any(
        item.status == "open" and item.text == new_text for item in context.pinned.questions[1:]
    ):
        raise DiscussionStateConflict("assumption_support_missing")
