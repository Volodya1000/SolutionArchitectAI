"""Proof boundary for creation: prose cannot establish absence of reusable responsibility."""

from solution_architect_ai.application.internal.architecture.applicability.roles import (
    DesignRuleFailure,
    validate_role_assignment,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureObject, ObjectKind


def creation_review_issue(context: DesignContext) -> ValidationIssue | None:
    unresolved: list[str] = [
        str(component.id)
        for component in context.model.objects
        if component.kind == ObjectKind.COMPONENT and not _formally_excluded(context, component)
    ]
    if not unresolved:
        return None
    return ValidationIssue(
        "creation_necessity_unproven",
        context.requirement_ref.id,
        "result.choice.necessity",
        "Необходимость нового компонента требует решения архитектора: для существующих "
        "компонентов не доказано отсутствие подходящей ответственности типизированными фактами. "
        "Подтвердите переиспользование или документируйте несовместимость; сходство имён и "
        "свободного текста не является доказательством. Компоненты: "
        + ", ".join(unresolved[:10])
        + (f"; ещё {len(unresolved) - 10}" if len(unresolved) > 10 else ""),
    )


def _formally_excluded(context: DesignContext, component: ArchitectureObject) -> bool:
    try:
        validate_role_assignment(context, component)
    except DesignRuleFailure as error:
        return error.issue.code == "mandatory_role_conflict"
    return False
