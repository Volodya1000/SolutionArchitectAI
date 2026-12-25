"""Server-only, complete-catalogue scope confirmation; no model-authored clearance."""

from typing import Final
from uuid import UUID, uuid5

from pydantic import JsonValue

from solution_architect_ai.application.internal.architecture.applicability.readiness import (
    rule_applicability,
)
from solution_architect_ai.application.internal.architecture.serialization import (
    canonical_json,
    digest_text,
    model_payload,
)
from solution_architect_ai.application.internal.models.applicability_models import (
    REVIEW,
    ApplicabilityAudit,
    ApplicabilityReview,
)
from solution_architect_ai.application.internal.models.design_agent_models import DesignResponse
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.models.inbound.applicability_models import (
    ApplicabilityChoice,
    ApplicabilityKind,
)
from solution_architect_ai.domain.architecture.checks import (
    CheckOrigin,
    CheckOutcome,
    CheckResult,
    Freshness,
)
from solution_architect_ai.domain.architecture.common import (
    Quality,
    QualityStatus,
    SubjectKind,
    SubjectRef,
)
from solution_architect_ai.domain.architecture.model import ArchitectureObject
from solution_architect_ai.domain.architecture.requirements import (
    ArchitectureRule,
    Requirement,
    SourcePin,
)
from solution_architect_ai.domain.requirements import RequirementCategory

VALIDATOR: Final[str] = "architect-applicability/v1"
type Obligation = tuple[ApplicabilityKind, Requirement | ArchitectureRule]


def ambiguous_obligations(context: DesignContext) -> tuple[Obligation, ...]:
    return (
        *(
            (SubjectKind.REQUIREMENT, item)
            for item in context.model.requirements
            if item.id != context.requirement_ref.id
            and item.category
            in {RequirementCategory.CONSTRAINT, RequirementCategory.NON_FUNCTIONAL}
        ),
        *(
            (SubjectKind.RULE, item)
            for item in context.model.rules
            if item.mandatory and rule_applicability(context, item) is None
        ),
    )


def applicability_snapshot(
    context: DesignContext, response: DesignResponse, proposal_id: UUID
) -> str:
    scope: dict[str, JsonValue] = {
        "version": VALIDATOR,
        "proposal_id": str(proposal_id),
        "context_digest": context.input_digest,
        "requirement": str(context.requirement_ref.id),
        "requirement_revision": context.requirement_ref.revision,
        "view": str(context.view_id),
        "request": context.request_text,
        "feedback": context.feedback,
        "manifest": context.manifest_json,
        "catalogue": model_payload(context.model),
        "response": response.model_dump(mode="json"),
    }
    return digest_text(canonical_json(scope))


def _check_catalogue(context: DesignContext, choices: tuple[ApplicabilityChoice, ...]) -> None:
    expected: set[tuple[SubjectKind, UUID, int]] = {
        (kind, item.id, item.revision) for kind, item in ambiguous_obligations(context)
    }
    actual: list[tuple[SubjectKind, UUID, int]] = [
        (row.kind, row.id, row.revision) for row in choices
    ]
    if not expected or set(actual) != expected or len(actual) != len(expected):
        raise ValueError(
            "The complete ambiguous catalogue must be reviewed exactly once; known formal rules cannot be overridden"
        )


def checked_review(
    context: DesignContext,
    response: DesignResponse,
    proposal_id: UUID,
    choices: tuple[ApplicabilityChoice, ...],
    *,
    audit: ApplicabilityAudit,
    expected_snapshot: str,
) -> ApplicabilityReview:
    snapshot: str = applicability_snapshot(context, response, proposal_id)
    if snapshot != expected_snapshot:
        raise ValueError("Applicability snapshot is stale")
    _check_catalogue(context, choices)
    return ApplicabilityReview(
        "architect-applicability/v1",
        uuid5(proposal_id, f"applicability/{audit.operation_id}"),
        snapshot,
        choices,
        audit,
    )


def current_review(
    context: DesignContext, response: DesignResponse, proposal_id: UUID, review: ApplicabilityReview
) -> bool:
    if review.snapshot_digest != applicability_snapshot(context, response, proposal_id):
        return False
    try:
        _check_catalogue(context, review.choices)
    except ValueError:
        return False
    return True


def review_check(
    context: DesignContext, component: ArchitectureObject, review: ApplicabilityReview
) -> CheckResult:
    return review_subjects_check(
        context, (SubjectRef(SubjectKind.OBJECT, component.id, component.revision),), review
    )


def review_subjects_check(
    context: DesignContext, subjects: tuple[SubjectRef, ...], review: ApplicabilityReview
) -> CheckResult:
    refs: tuple[SubjectRef, ...] = (
        SubjectRef(
            SubjectKind.REQUIREMENT, context.requirement_ref.id, context.requirement_ref.revision
        ),
        *subjects,
        *(SubjectRef(choice.kind, choice.id, choice.revision) for choice in review.choices),
    )
    return CheckResult(
        review.id,
        "Применимость ограничений — решение архитектора",
        "Область подтверждена человеком; это не автоматическое доказательство SLA.",
        CheckOutcome.PASSED,
        REVIEW.dump_json(review).decode(),
        quality=Quality(
            QualityStatus.NEEDS_REVIEW, "Semantic sufficiency is a recorded human judgment"
        ),
        method=VALIDATOR,
        subject_refs=refs,
        source_ids=tuple(
            sorted((pin.id for pin in context.model.sources if isinstance(pin, SourcePin)), key=str)
        ),
        input_digest=review.snapshot_digest,
        validator_id=VALIDATOR,
        validator_version="1",
        evaluated_scope=tuple(sorted({ref.id for ref in refs}, key=str)),
        freshness=Freshness.CURRENT,
        origin=CheckOrigin.DOCUMENTARY_MANUAL,
    )
