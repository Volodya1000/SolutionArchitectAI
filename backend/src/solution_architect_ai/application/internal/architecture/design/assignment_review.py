from uuid import UUID

from solution_architect_ai.application.internal.architecture.design.component_candidate import (
    assignment_statement,
)
from solution_architect_ai.application.internal.architecture.design.design_creation_review import (
    creation_review_issue,
)
from solution_architect_ai.application.internal.architecture.design.design_decisions import (
    assignment_decisions,
)
from solution_architect_ai.application.internal.architecture.design.design_serialization import (
    digest_text,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CreateInternalComponent,
    DesignProposal,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignContext,
)
from solution_architect_ai.application.internal.models.design_preview_models import (
    DesignPreview,
    DesignPreviewStatus,
)
from solution_architect_ai.application.protocols.outbound.architecture_codec_protocols import (
    ArchitectureCodec,
)
from solution_architect_ai.domain.architecture.common import (
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.diagnostics import ValidationIssue
from solution_architect_ai.domain.architecture.model import (
    ArchitectureObject,
    Decision,
    DecisionStatus,
)


def assignment_review(
    context: DesignContext,
    result: DesignProposal,
    component: ArchitectureObject,
    decision_id: UUID,
    codec: ArchitectureCodec,
) -> DesignPreview | None:
    related: tuple[Decision, ...] = assignment_decisions(context)
    existing: Decision | None = next(
        (item for item in context.model.decisions if item.id == decision_id), None
    )
    if existing is not None and len(related) <= 1:
        return _existing_assignment(context, existing, component, codec)
    if related:
        return _checked_existing_assignments(context, related, component, codec)
    if isinstance(result.choice, CreateInternalComponent):
        issue: ValidationIssue | None = creation_review_issue(context)
        if issue is not None:
            return DesignPreview(DesignPreviewStatus.NEEDS_INPUT, diagnostics=(issue,))
    return None


def _existing_assignment(
    context: DesignContext,
    existing: Decision,
    component: ArchitectureObject,
    codec: ArchitectureCodec,
) -> DesignPreview:
    if (
        existing.status == DecisionStatus.ACCEPTED
        and existing.requirement_refs == (context.requirement_ref,)
        and existing.subject_refs
        == (SubjectRef(SubjectKind.OBJECT, component.id, component.revision),)
        and existing.proposal.startswith(assignment_statement(context, component) + "\n")
        and existing.alternative.strip()
    ):
        return DesignPreview(
            DesignPreviewStatus.ALREADY_ACCOUNTED,
            candidate=context.model,
            candidate_digest=digest_text(codec.encode(context.model)),
        )
    return DesignPreview(
        DesignPreviewStatus.CONFLICT,
        diagnostics=(
            ValidationIssue(
                "assignment_conflict",
                existing.id,
                "decisions",
                "The assignment key is occupied by another revision, component or decision state; review is required",
            ),
        ),
    )


def _checked_existing_assignments(
    context: DesignContext,
    decisions: tuple[Decision, ...],
    component: ArchitectureObject,
    codec: ArchitectureCodec,
) -> DesignPreview:
    same: bool = all(
        context.requirement_ref in decision.requirement_refs
        and decision.subject_refs
        == (SubjectRef(SubjectKind.OBJECT, component.id, component.revision),)
        for decision in decisions
    )
    diagnostics: tuple[ValidationIssue, ...] = tuple(
        ValidationIssue(
            "accepted_assignment_preserved" if same else "accepted_assignment_review_required",
            decision.id,
            "decisions",
            f"Решение {decision.id} revision {decision.revision} уже принято. "
            "Новое назначение не создаётся; изменение или уточнение области требует обсуждения и отдельного пересмотра.",
        )
        for decision in decisions
    )
    return DesignPreview(
        DesignPreviewStatus.ALREADY_ACCOUNTED if same else DesignPreviewStatus.NEEDS_INPUT,
        candidate=context.model if same else None,
        candidate_digest=digest_text(codec.encode(context.model)) if same else None,
        diagnostics=diagnostics,
    )
