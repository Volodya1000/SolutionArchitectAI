"""Explicit exception use never becomes permission from free text alone."""

from uuid import UUID

from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignExceptionUse,
    DesignInteractionProposal,
    InteractionOperation,
    InterfaceOperation,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    RuleException,
    SourcePin,
)
from solution_architect_ai.domain.requirements import EvidenceStatus


def validate_exception_uses(result: DesignInteractionProposal, context: DesignContext) -> None:
    aliases: dict[str, DesignAlias] = {item.alias: item for item in context.aliases}
    seen: set[tuple[str, UUID]] = set()
    for use in result.exception_uses:
        identity: tuple[str, UUID] = use.rule_ref, use.exception_id
        if identity in seen:
            raise EvidenceValidationFailure("exception_uses", "duplicate_exception_use")
        seen.add(identity)
        _validate_exception(use, result, context, aliases)


def _validate_exception(
    use: DesignExceptionUse,
    result: DesignInteractionProposal,
    context: DesignContext,
    aliases: dict[str, DesignAlias],
) -> None:
    rule: ArchitectureRule
    exception: RuleException
    source: DesignAlias
    rule, exception, source = _exception_binding(use, context, aliases)
    _validate_exception_scope(use, exception, _relevant_refs(result), aliases)
    _validate_exception_source(use, rule, exception, source, context)


def _exception_binding(
    use: DesignExceptionUse, context: DesignContext, aliases: dict[str, DesignAlias]
) -> tuple[ArchitectureRule, RuleException, DesignAlias]:
    rule_alias: DesignAlias | None = aliases.get(use.rule_ref)
    if rule_alias is None or rule_alias.ref.kind != SubjectKind.RULE:
        raise EvidenceValidationFailure("exception_uses", "unknown_exception_or_source")
    rule: ArchitectureRule | None = next(
        (item for item in context.model.rules if item.id == rule_alias.ref.id), None
    )
    exception: RuleException | None = (
        next((item for item in rule.exceptions if item.id == use.exception_id), None)
        if rule
        else None
    )
    source: DesignAlias | None = aliases.get(use.source_ref)
    if rule is None or exception is None or source is None or source.ref.kind != SubjectKind.SOURCE:
        raise EvidenceValidationFailure("exception_uses", "unknown_exception_or_source")
    return rule, exception, source


def _validate_exception_scope(
    use: DesignExceptionUse,
    exception: RuleException,
    relevant: set[str],
    aliases: dict[str, DesignAlias],
) -> None:
    if not exception.scope_ids or not exception.basis.strip() or not exception.text.strip():
        raise EvidenceValidationFailure("exception_uses", "exception_scope_or_basis_missing")
    if len(set(use.scope_refs)) != len(use.scope_refs) or any(
        ref not in relevant or ref not in aliases or aliases[ref].ref.id not in exception.scope_ids
        for ref in use.scope_refs
    ):
        raise EvidenceValidationFailure(
            "exception_uses.scope_refs", "exception_scope_not_declared_or_unrelated"
        )


def _validate_exception_source(
    use: DesignExceptionUse,
    rule: ArchitectureRule,
    exception: RuleException,
    source: DesignAlias,
    context: DesignContext,
) -> None:
    pin: SourcePin | None = next((item for item in rule.evidence if item.id == source.ref.id), None)
    verified: bool = (
        pin is not None
        and pin in context.model.sources
        and pin.evidence_status == EvidenceStatus.VERIFIED
    )
    quote: str = pin.quote or "" if pin else ""
    supported: bool = (
        bool(quote)
        and use.quote in quote
        and exception.text in use.quote
        and exception.basis in use.quote
    )
    if not verified or not supported:
        raise EvidenceValidationFailure("exception_uses.quote", "exception_source_unverified")


def _relevant_refs(result: DesignInteractionProposal) -> set[str]:
    refs: set[str] = set()
    operation: InterfaceOperation | InteractionOperation
    for operation in result.operations:
        if operation.existing_ref:
            refs.add(operation.existing_ref)
        if isinstance(operation, InterfaceOperation):
            refs.add(operation.owner_ref)
        else:
            refs.update((operation.initiator_ref, operation.receiver_ref, operation.interface_ref))
    return refs
