from uuid import UUID

from solution_architect_ai.application.errors.chat_errors import Missing
from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
    DecisionResult,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.discussion_models import (
    AssumptionSubject,
    QuestionSubject,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)


def question_scope(
    subject: QuestionSubject | AssumptionSubject, state: ClarificationView
) -> ClarificationView:
    decision: DecisionResult | None = None
    if isinstance(subject, AssumptionSubject):
        decision = next((d for d in state.decisions if d.decision_id == subject.decision_id), None)
        if decision is None:
            raise Missing("assumption")
        if (
            decision.kind != "assumption"
            or decision.revision != subject.revision
            or decision.resolution != "pending"
        ):
            raise ClarificationConflict("stale_assumption_revision")
    question_id: UUID = (
        subject.question_id
        if isinstance(subject, QuestionSubject)
        else decision.question_id
        if decision
        else subject.decision_id
    )
    revision: int = (
        subject.revision
        if isinstance(subject, QuestionSubject)
        else decision.question_revision
        if decision
        else 0
    )
    target: ClarificationQuestion | None = next(
        (q for q in state.questions if q.id == question_id), None
    )
    if target is None or state.run_id != subject.run_id:
        raise Missing("question")
    if target.revision != revision or target.status != ("assumed" if decision else "open"):
        raise ClarificationConflict("stale_question_revision")
    ids: set[UUID] = set(target.requirement_ids)
    requirements: list[RequirementView] = [r for r in state.requirements if r.id in ids]
    if {r.id for r in requirements} != ids:
        raise Missing("question_requirement")
    related: list[ClarificationQuestion] = sorted(
        (q for q in state.questions if q.id != target.id and ids.intersection(q.requirement_ids)),
        key=lambda q: q.id,
    )
    revisions: set[tuple[UUID, int]] = {(q.id, q.revision) for q in related}
    decisions: list[DecisionResult] = sorted(
        (
            d
            for d in state.decisions
            if (d.question_id, d.question_revision) in revisions and d.resolution != "rejected"
        ),
        key=lambda d: d.decision_id,
    )
    if decision is not None:
        decisions.insert(0, decision)
    decision_ids: set[UUID] = {d.decision_id for d in decisions}
    return ClarificationView(
        run_id=state.run_id,
        history_id=state.history_id,
        initialized=state.initialized,
        questions=[target, *related],
        requirements=requirements,
        decisions=decisions,
        risks=sorted((r for r in state.risks if r.decision_id in decision_ids), key=lambda r: r.id),
    )


def question_sources(state: ClarificationView) -> list[SourceRef]:
    return [*state.questions[0].sources, *(s for r in state.requirements for s in r.sources)]


def source_versions(sources: list[SourceRef]) -> list[SourceVersion]:
    return list(
        dict.fromkeys(
            SourceVersion(version_id=s.version_id, sha256=s.sha256)
            for s in sources
            if s.version_id and s.sha256
        )
    )
