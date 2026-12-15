from typing import Literal
from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Conflict
from solution_architect_ai.application.internal.context.discussion.question_scope import (
    source_versions,
)
from solution_architect_ai.application.internal.models.answer_review_models import (
    AssumptionCandidate,
    ProposalMetadata,
)
from solution_architect_ai.application.models.inbound.answer_review import (
    AnswerEvent,
    AssumptionContent,
    AssumptionProposal,
    AssumptionPurpose,
    MoreInformation,
    PrepareAssumption,
    RefineAssumption,
    RefineVerification,
    ReviewEvent,
    VerificationContent,
    VerificationProposal,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    AnswerClarification,
    ClarificationQuestion,
    DecisionResult,
    NewRemainder,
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


def proposal_metadata(
    context: ReviewContext,
    command: PrepareAssumption | RefineAssumption | RefineVerification,
    audit: ReviewEvent,
    model: str,
) -> ProposalMetadata:
    previous: AssumptionProposal | VerificationProposal | None = next(
        (
            e
            for e in reversed(context.events)
            if isinstance(e, (AssumptionProposal, VerificationProposal))
        ),
        None,
    )
    return ProposalMetadata(
        operation_id=audit.operation_id,
        version=audit.version,
        author_id=audit.author_id,
        author=audit.author,
        created_at=audit.created_at,
        previous_id=previous.proposal_id if previous else None,
        message_ids=tuple(m.id for m in context.messages),
        origin="model" if isinstance(command, PrepareAssumption) else "architect",
        model=model if isinstance(command, PrepareAssumption) else None,
    )


def assumption_proposal(
    context: ReviewContext,
    common: ProposalMetadata,
    content: AssumptionContent,
    purpose: Literal["accept", "replace"],
    reason: str,
) -> AssumptionProposal:
    decision: DecisionResult | None = target_decision(context) if purpose == "replace" else None
    return AssumptionProposal(
        **common.model_dump(),
        purpose=purpose,
        content=content,
        reason=reason,
        decision_id=decision.decision_id if decision else None,
        expected_revision=decision.revision if decision else None,
    )


def verification_proposal(
    context: ReviewContext, common: ProposalMetadata, content: VerificationContent
) -> VerificationProposal:
    decision: DecisionResult = target_decision(context)
    return VerificationProposal(
        **common.model_dump(),
        content=content,
        decision_id=decision.decision_id,
        expected_revision=decision.revision,
    )


def refined_assumption(
    context: ReviewContext, common: ProposalMetadata, command: RefineAssumption
) -> AssumptionProposal:
    previous: AnswerEvent = context.events[-1]
    if not isinstance(previous, AssumptionProposal):
        raise Conflict("answer_review_changed")
    return assumption_proposal(context, common, command.content, previous.purpose, command.reason)


def propose_assumption(
    context: ReviewContext,
    command: PrepareAssumption | RefineAssumption | RefineVerification,
    audit: ReviewEvent,
    candidate: AssumptionCandidate | None,
    model: str,
) -> AssumptionProposal | VerificationProposal | MoreInformation:
    if candidate is not None and candidate.question is not None:
        return MoreInformation(
            **audit.model_dump(),
            question=candidate.question,
            message_ids=tuple(m.id for m in context.messages),
        )
    common: ProposalMetadata = proposal_metadata(context, command, audit, model)
    if isinstance(command, RefineAssumption):
        return refined_assumption(context, common, command)
    if isinstance(command, RefineVerification):
        return verification_proposal(context, common, command.content)
    if candidate is None or candidate.reason is None:
        raise Conflict("assumption_generation_failed")
    if candidate.assumption is not None:
        return assumption_proposal(
            context,
            common,
            candidate.assumption,
            assumption_purpose(command.purpose),
            candidate.reason,
        )
    if candidate.verification is None:
        raise Conflict("assumption_generation_failed")
    return verification_proposal(context, common, candidate.verification)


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
                open_remainder=content.open_remainder,
                remainder=content.remainder,
            ),
        )
    question: ClarificationQuestion = context.pinned.questions[0]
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
            open_remainder=content.remainder.text
            if isinstance(content.remainder, NewRemainder)
            else content.open_remainder,
        ),
    )


def assumption_purpose(purpose: AssumptionPurpose) -> Literal["accept", "replace"]:
    if purpose not in {"accept", "replace"}:
        raise Conflict("assumption_operation_unavailable")
    return purpose
