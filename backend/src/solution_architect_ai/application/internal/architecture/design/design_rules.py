"""One explicit, versioned role check. Free text is never parsed as executable policy.

Preparation contract: mandatory rule formalization.validator_id is
``component-responsibility-separation/v1``, expression is ``role_a|role_b``;
scope.context contains ``responsibility_role:<requirement UUID>`` and the
chosen object declares ``role`` or ``roles`` attributes. All remain pinned
facts in the context. Rule and object names/codes have no policy meaning.
"""

from typing import Final

from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignNeedsInput,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import ArchitectureObject
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule

ROLE_VALIDATOR: Final[str] = "component-responsibility-separation/v1"


class DesignRuleFailure(EvidenceValidationFailure):
    def __init__(self, issue: ValidationIssue) -> None:
        super().__init__(issue.field, issue.code)
        self.issue: ValidationIssue = issue


def _role_rules(context: DesignContext) -> tuple[ArchitectureRule, ...]:
    return tuple(
        item
        for item in context.model.rules
        if item.mandatory and item.formalization.validator_id == ROLE_VALIDATOR
    )


def responsibility_role(context: DesignContext) -> str | None:
    if context.model.scope is None:
        return None
    values: set[str] = {
        item.value
        for item in context.model.scope.context
        if item.name == f"responsibility_role:{context.requirement_ref.id}"
        and isinstance(item.value, str)
        and item.value.strip()
    }
    return next(iter(values)) if len(values) == 1 else None


def forbidden_roles(rule: ArchitectureRule, role: str | None) -> set[str] | None:
    expression: str = rule.formalization.expression or ""
    roles: set[str] = {item.strip() for item in expression.split("|") if item.strip()}
    if len(roles) != 2 or role is None:
        return None
    return roles - {role} if role in roles else set()


def preflight_question(context: DesignContext) -> DesignResponse | None:
    rule: ArchitectureRule
    for rule in _role_rules(context):
        if forbidden_roles(rule, responsibility_role(context)) is None:
            alias: str = next(
                item.alias
                for item in context.aliases
                if item.ref.kind == SubjectKind.RULE and item.ref.id == rule.id
            )
            quote: str = rule.text.lstrip()[:2000]
            return DesignResponse(
                result=DesignNeedsInput(
                    tag="needs_input",
                    question="Какую роль выполняет выбранное требование в обязательном разделении?",
                    gap="Область обязательного запрета не подтверждена явным фактом роли требования.",
                    dependent_decision="Выбрать компонент для назначения ответственности без нарушения правила.",
                    available_evidence=tuple(
                        [DesignCitation(ref=alias, quote=quote)] if quote else []
                    ),
                )
            )
    return None


def validate_role_assignment(context: DesignContext, component: ArchitectureObject) -> None:
    roles: set[str] = _component_roles(context, component)
    rule: ArchitectureRule
    for rule in _role_rules(context):
        forbidden: set[str] | None = forbidden_roles(rule, responsibility_role(context))
        issue: ValidationIssue | None = _role_assignment_issue(rule, forbidden, roles)
        if issue is not None:
            raise DesignRuleFailure(issue)


def _role_assignment_issue(
    rule: ArchitectureRule,
    forbidden: set[str] | None,
    roles: set[str],
) -> ValidationIssue | None:
    if forbidden is None or (forbidden and not roles):
        return ValidationIssue(
            "mandatory_role_unknown",
            rule.id,
            "choice.existing_ref",
            "The mandatory rule requires explicit pinned responsibility roles",
        )
    if forbidden & roles:
        return ValidationIssue(
            "mandatory_role_conflict",
            rule.id,
            "choice.existing_ref",
            f"Selected component conflicts with rule revision {rule.revision}",
        )
    return None


def _component_roles(context: DesignContext, component: ArchitectureObject) -> set[str]:
    return {
        role
        for alias in context.aliases
        if alias.ref.kind == SubjectKind.OBJECT and alias.ref.id == component.id
        for role in alias.roles
    }
