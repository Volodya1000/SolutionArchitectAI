"""Conservative assignment scope from Domain references, never decision prose or UUIDs."""

from uuid import UUID

from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignNeedsInput,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import Decision, DecisionStatus, ObjectKind


def assignment_decisions(context: DesignContext) -> tuple[Decision, ...]:
    decisions: list[Decision] = []
    decision: Decision
    for decision in context.model.decisions:
        if decision.status != DecisionStatus.ACCEPTED or not any(
            ref.id == context.requirement_ref.id for ref in decision.requirement_refs
        ):
            continue
        # Non-component typed subjects establish an independent scope. Missing subjects
        # do not prove independence; Domain has no finer responsibility-scope identity.
        if _overlaps_assignment_scope(context, decision):
            decisions.append(decision)
    return tuple(decisions)


def _overlaps_assignment_scope(context: DesignContext, decision: Decision) -> bool:
    kinds: dict[UUID, ObjectKind] = {item.id: item.kind for item in context.model.objects}
    return not decision.subject_refs or any(
        ref.kind == SubjectKind.OBJECT and kinds.get(ref.id) in {None, ObjectKind.COMPONENT}
        for ref in decision.subject_refs
    )


def decision_question(context: DesignContext) -> DesignResponse | None:
    decisions: tuple[Decision, ...] = assignment_decisions(context)
    if not decisions:
        return None
    decision: Decision = decisions[0]
    alias: DesignAlias = next(
        item
        for item in context.aliases
        if item.ref.kind == SubjectKind.DECISION and item.ref.id == decision.id
    )
    quote: str = alias.text.lstrip()[:2000]
    return DesignResponse(
        result=DesignNeedsInput(
            tag="needs_input",
            question=f"Обсудить сохранение ответственности или отдельный формальный пересмотр решения {decision.id} revision {decision.revision}?",
            gap=f"Принятое решение {decision.id} revision {decision.revision} уже учитывает требование {context.requirement_ref.id}. Область ответственности принятого решения нельзя молча заменить или продублировать; актуальность: {decision.freshness}.",
            dependent_decision="Сохранить принятое назначение. Перенос или независимость новой области требует явного решения архитектора; этот процесс не пересматривает принятые решения.",
            available_evidence=tuple(
                [DesignCitation(ref=alias.alias, quote=quote)] if quote.strip() else []
            ),
        )
    )
