from uuid import UUID, uuid4

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.agents.assumption_agent import AssumptionCandidate
from solution_architect_ai.application.internal.context.discussion.question_scope import (
    source_versions,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerEvent,
    AssumptionContent,
    AssumptionProposal,
    MoreInformation,
    PrepareAssumption,
    RefineAssumption,
    RefineVerification,
    ReviewEvent,
    VerificationProposal,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    DecisionResult,
    ReplaceAssumption,
    ResolveAssumption,
)
from solution_architect_ai.application.models.outbound.answer_review import ReviewContext
from solution_architect_ai.application.protocols.outbound.answer_review_protocols import (
    AnswerReviewStore,
)


def target_decision(context: ReviewContext) -> DecisionResult:
    decision: DecisionResult | None = next(
        (
            d
            for d in context.pinned.decisions
            if d.question_id == context.pinned.questions[0].id
            and d.question_revision == context.pinned.questions[0].revision
        ),
        None,
    )
    if decision is None or decision.kind != "assumption" or decision.resolution != "pending":
        raise Conflict("stale_assumption_revision")
    return decision


def propose_assumption(
    context: ReviewContext,
    command: PrepareAssumption | RefineAssumption | RefineVerification,
    audit: ReviewEvent,
    candidate: AssumptionCandidate | None,
    model: str,
) -> AssumptionProposal | VerificationProposal | MoreInformation:
    ids: tuple[UUID, ...] = tuple(m.id for m in context.messages)
    previous: AnswerEvent | None = next(
        (
            e
            for e in reversed(context.events)
            if isinstance(e, (AssumptionProposal, VerificationProposal))
        ),
        None,
    )
    previous_id: UUID | None = (
        previous.proposal_id
        if isinstance(previous, (AssumptionProposal, VerificationProposal))
        else None
    )
    if candidate is not None and candidate.question is not None:
        return MoreInformation(**audit.model_dump(), question=candidate.question, message_ids=ids)
    content: AssumptionContent | None = (
        command.content
        if isinstance(command, RefineAssumption)
        else candidate.assumption
        if candidate
        else None
    )
    common: dict[str, object] = audit.model_dump() | {
        "proposal_id": uuid4(),
        "previous_id": previous_id,
        "message_ids": ids,
        "origin": "model" if isinstance(command, PrepareAssumption) else "architect",
        "model": model if isinstance(command, PrepareAssumption) else None,
    }
    if content is not None:
        purpose: str = (
            command.purpose
            if isinstance(command, PrepareAssumption)
            else previous.purpose
            if isinstance(previous, AssumptionProposal)
            else "accept"
        )
        decision: DecisionResult | None = target_decision(context) if purpose == "replace" else None
        if purpose == "replace" and content.open_remainder is not None:
            raise Conflict("replacement_remainder_requires_question")
        reason: str | None = (
            command.reason
            if isinstance(command, RefineAssumption)
            else candidate.reason
            if candidate
            else None
        )
        return AssumptionProposal.model_validate(
            common
            | {
                "purpose": purpose,
                "content": content,
                "reason": reason,
                "decision_id": decision.decision_id if decision else None,
                "expected_revision": decision.revision if decision else None,
            }
        )
    decision = target_decision(context)
    return VerificationProposal.model_validate(
        common
        | {
            "content": command.content
            if isinstance(command, RefineVerification)
            else candidate.verification
            if candidate
            else None,
            "decision_id": decision.decision_id,
            "expected_revision": decision.revision,
        }
    )


async def apply_assumption(
    store: AnswerReviewStore,
    context: ReviewContext,
    proposal: AssumptionProposal | VerificationProposal,
    operation_id: UUID,
) -> DecisionResult:
    if isinstance(proposal, VerificationProposal):
        return await store.resolve(
            proposal.decision_id,
            ResolveAssumption(
                operation_id=operation_id,
                expected_revision=proposal.expected_revision,
                resolution=proposal.content.resolution,
                reason=proposal.content.evidence,
            ),
        )
    content: AssumptionContent = proposal.content
    if proposal.purpose == "replace":
        decision: DecisionResult = target_decision(context)
        return await store.replace(
            decision.decision_id,
            ReplaceAssumption(
                operation_id=operation_id,
                expected_revision=decision.revision,
                reason=proposal.reason,
                text=content.text,
                basis=content.basis,
                assumption=content.assumption,
                scope=content.scope,
            ),
        )
    question = context.pinned.questions[0]
    return await store.answer(
        context.pinned.run_id,
        question.id,
        AnswerClarification(
            operation_id=operation_id,
            expected_question_revision=question.revision,
            source_versions=source_versions(question.sources),
            kind="assumption",
            text=content.text,
            basis=content.basis,
            assumption=content.assumption,
            scope=content.scope,
            open_remainder=content.open_remainder,
        ),
    )
