"""Traceability is mechanical; untyped applicability and claim meaning are not.

The frozen task catalog has no requirement-dependency or constraint-scope
relation. Constraints/nonfunctional requirements therefore need explicit scoped
architect confirmation through the server review action. Ordinary unrelated functional requirements are not obligations
of this assignment. Only the existing role policy can establish rule applicability;
neither codes, names, text mentions nor a citation establish it.
"""

from solution_architect_ai.application.internal.architecture.applicability.roles import (
    ROLE_VALIDATOR,
    forbidden_roles,
    responsibility_role,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignDataProposal,
    DesignInteractionProposal,
    DesignProposal,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.models.inbound.applicability_models import (
    Applicability,
    ApplicabilityChoice,
)
from solution_architect_ai.domain.architecture.common import SubjectKind, SubjectRef
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.requirements import ArchitectureRule, Requirement
from solution_architect_ai.domain.requirements import EvidenceStatus, RequirementCategory


def _support_binding(
    context: DesignContext, record: Requirement | ArchitectureRule
) -> DesignAlias | None:
    reference: SubjectRef = SubjectRef(
        SubjectKind.REQUIREMENT if isinstance(record, Requirement) else SubjectKind.RULE,
        record.id,
        record.revision,
    )
    return next(
        (
            alias
            for alias in context.aliases
            if alias.ref == reference and alias.analysis_ref is None
        ),
        None,
    )


def _support_texts(record: Requirement | ArchitectureRule) -> tuple[str, ...]:
    return (
        (record.original_text, record.normalized_text)
        if isinstance(record, Requirement)
        else (record.text,)
    )


def _source_issue(
    context: DesignContext, record: Requirement | ArchitectureRule
) -> ValidationIssue | None:
    binding: DesignAlias | None = _support_binding(context, record)
    if (
        binding is not None
        and binding.pins
        and all(
            pin.evidence_status == EvidenceStatus.VERIFIED and pin in context.model.sources
            for pin in binding.pins
        )
        and any(
            pin.quote and text in pin.quote
            for text in _support_texts(record)
            for pin in binding.pins
        )
    ):
        return None
    return ValidationIssue(
        "mandatory_support_unverified",
        record.id,
        "result.rationale.evidence",
        f"{record.code or record.id} ({record.id}), revision {record.revision}: "
        "источник основания не подтверждён текущим проверенным контекстом "
        "либо не содержит непрерывный полный текст основания. Нужна проверка архитектора.",
    )


def support_issue(
    context: DesignContext,
    proposal: DesignProposal | DesignDataProposal | DesignInteractionProposal,
    record: Requirement | ArchitectureRule,
) -> ValidationIssue | None:
    binding: DesignAlias | None = _support_binding(context, record)
    texts: tuple[str, ...] = _support_texts(record)
    label: str = f"{record.code or record.id} ({record.id}), revision {record.revision}"
    quotes: tuple[str, ...] = tuple(
        citation.quote
        for citation in proposal.rationale.evidence
        if binding is not None and citation.ref == binding.alias
    )
    complete: tuple[str, ...] = tuple(
        text for text in texts if text in quotes or "".join(quotes) == text
    )
    if not complete:
        return ValidationIssue(
            "mandatory_support_missing",
            record.id,
            "result.rationale.evidence",
            f"{label}: в обосновании нет полной цитаты текущего основания "
            "или её точной последовательности фрагментов. "
            "Цитаты в альтернативе или оценке кандидатов не обосновывают выбранное решение.",
        )
    return _source_issue(context, record)


def _applicability_issue(
    context: DesignContext,
    proposal: DesignProposal | DesignDataProposal | DesignInteractionProposal,
    record: Requirement | ArchitectureRule,
) -> ValidationIssue:
    traceability: ValidationIssue | None = support_issue(context, proposal, record)
    label: str = f"{record.code or record.id} ({record.id}), revision {record.revision}"
    return ValidationIssue(
        "support_applicability_unknown",
        record.id,
        "result.rationale.evidence",
        f"{label}: применимость к назначению ответственности за требование "
        f"{context.requirement_ref.id} revision {context.requirement_ref.revision} "
        "не определена типизированными фактами. Архитектор должен определить область "
        "ограничения и достаточность обоснования; точная цитата не доказывает выполнение условия. "
        + (
            traceability.message
            if traceability
            else "Полная цитата есть; смысловая проверка открыта."
        ),
    )


def rule_applicability(context: DesignContext, rule: ArchitectureRule) -> bool | None:
    if (
        context.design_scope != "component_responsibility"
        or rule.formalization.validator_id != ROLE_VALIDATOR
    ):
        return None
    forbidden: set[str] | None = forbidden_roles(rule, responsibility_role(context))
    if forbidden is None:
        return None
    if not forbidden:
        return False
    # The role validator does not interpret documentary exceptions.
    return None if rule.exceptions else True


def _reviewed_issue(
    context: DesignContext,
    proposal: DesignProposal | DesignDataProposal | DesignInteractionProposal,
    record: Requirement | ArchitectureRule,
    review: ApplicabilityReview | None,
) -> ValidationIssue | None:
    kind: SubjectKind = (
        SubjectKind.REQUIREMENT if isinstance(record, Requirement) else SubjectKind.RULE
    )
    choice: ApplicabilityChoice | None = (
        next(
            (
                row
                for row in review.choices
                if row.kind == kind and row.id == record.id and row.revision == record.revision
            ),
            None,
        )
        if review
        else None
    )
    if choice is None or choice.applicability == Applicability.UNRESOLVED:
        return _applicability_issue(context, proposal, record)
    if choice.applicability == Applicability.NOT_APPLICABLE:
        return _source_issue(context, record)
    missing: ValidationIssue | None = support_issue(context, proposal, record)
    if missing is not None:
        return missing
    if not choice.semantic_reviewed:
        return ValidationIssue(
            "support_semantic_review_required",
            record.id,
            "applicability",
            f"{record.code or record.id}: полная цитата подтверждает источник. "
            "Архитектор ещё не подтвердил достаточность обоснования для применимого условия.",
        )
    return None


def _requirement_readiness_issue(
    context: DesignContext,
    proposal: DesignProposal | DesignDataProposal | DesignInteractionProposal,
    requirement: Requirement,
    review: ApplicabilityReview | None = None,
) -> ValidationIssue | None:
    if requirement.id == context.requirement_ref.id:
        return support_issue(context, proposal, requirement)
    if requirement.category in {RequirementCategory.CONSTRAINT, RequirementCategory.NON_FUNCTIONAL}:
        return _reviewed_issue(context, proposal, requirement, review)
    return None


def _rule_readiness_issue(
    context: DesignContext,
    proposal: DesignProposal | DesignDataProposal | DesignInteractionProposal,
    rule: ArchitectureRule,
    review: ApplicabilityReview | None = None,
) -> ValidationIssue | None:
    if not rule.mandatory:
        return None
    applicable: bool | None = rule_applicability(context, rule)
    if applicable is None:
        return _reviewed_issue(context, proposal, rule, review)
    return support_issue(context, proposal, rule) if applicable else None


def readiness_issues(
    context: DesignContext,
    proposal: DesignProposal | DesignDataProposal | DesignInteractionProposal,
    review: ApplicabilityReview | None = None,
) -> tuple[ValidationIssue, ...]:
    return (
        *(
            issue
            for requirement in context.model.requirements
            if (issue := _requirement_readiness_issue(context, proposal, requirement, review))
            is not None
        ),
        *(
            issue
            for rule in context.model.rules
            if (issue := _rule_readiness_issue(context, proposal, rule, review)) is not None
        ),
    )
