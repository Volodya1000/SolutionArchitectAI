from uuid import UUID, uuid5

from solution_architect_ai.application.errors.proposal_errors import (
    DraftVersionConflict,
    ProposalErrorCode,
    ProposalFailure,
)
from solution_architect_ai.application.internal.architecture.workspace.draft_validation import (
    validate_draft_model,
)
from solution_architect_ai.application.models.inbound.task_models import (
    TaskArchitectureStatus,
    TaskBinding,
    TaskGitState,
)
from solution_architect_ai.application.models.outbound.architecture_models import (
    DecodedModel,
    DraftRevision,
)
from solution_architect_ai.domain.architecture.analysis import AnalysisSnapshot
from solution_architect_ai.domain.architecture.common import EntityRevision
from solution_architect_ai.domain.architecture.model import ArchitectureModel, DecisionStatus
from solution_architect_ai.domain.architecture.requirements import Requirement


def validate_proposal_binding(status: TaskArchitectureStatus, expected: TaskBinding) -> None:
    binding: TaskBinding = status.binding
    if (
        binding.task_id != expected.task_id
        or binding.project_id != expected.project_id
        or binding.workspace_id != expected.workspace_id
        or binding.repository_id != expected.repository_id
        or binding.branch_ref != expected.branch_ref
    ):
        raise ProposalFailure(ProposalErrorCode.SCOPE_MISMATCH, "Proposal task scope changed")
    if (
        binding.git_state != TaskGitState.READY
        or binding.branch_ref is None
        or binding.base_main_sha is None
        or binding.head_sha is None
        or status.observed_head is None
    ):
        raise ProposalFailure(
            ProposalErrorCode.BASE_UNAVAILABLE, "Task base requires initialization or review"
        )
    if status.pending_operations:
        raise ProposalFailure(
            ProposalErrorCode.BASE_PENDING, "Task has an unfinished architecture operation"
        )
    if binding.head_sha != status.observed_head:
        raise ProposalFailure(
            ProposalErrorCode.GIT_HEAD_CONFLICT, "Task HEAD requires reconciliation"
        )


def validate_proposal_model(
    revision: DraftRevision, decoded: DecodedModel, binding: TaskBinding
) -> ArchitectureModel:
    model: ArchitectureModel | None = decoded.model
    if (
        revision.task_id != binding.task_id
        or revision.canonical_json is None
        or not revision.validation.valid
        or not decoded.validation.valid
        or model is None
    ):
        raise ProposalFailure(
            ProposalErrorCode.DRAFT_INVALID, "Current draft must be structurally valid"
        )
    if not validate_draft_model(model, binding.workspace_id).valid:
        raise ProposalFailure(
            ProposalErrorCode.DRAFT_INVALID, "Current draft must be structurally valid"
        )
    if model.scope is not None and model.scope.task_id != binding.task_id:
        raise ProposalFailure(ProposalErrorCode.SCOPE_MISMATCH, "Draft belongs to another task")
    return model


def effective_proposal_base(status: TaskArchitectureStatus, revision: DraftRevision) -> str:
    if status.draft_version != revision.version or status.draft_base != revision.base_head:
        raise DraftVersionConflict("Current draft changed during proposal preparation")
    effective: str | None = (
        status.published_head
        if status.published_draft_version == revision.version
        else revision.base_head
    )
    if revision.base_head is None or effective is None:
        raise ProposalFailure(
            ProposalErrorCode.DRAFT_BASE_CONFLICT,
            "Review and accept the draft base before proposing changes",
        )
    if effective != status.observed_head:
        raise ProposalFailure(
            ProposalErrorCode.DRAFT_BASE_CONFLICT,
            "Review and accept the current task HEAD as draft base",
        )
    return effective


def validate_imported_analysis(
    current: ArchitectureModel, frozen: ArchitectureModel, requirement_ref: EntityRevision | None
) -> tuple[EntityRevision, ...]:
    analysis: AnalysisSnapshot | None = current.analysis
    if (
        analysis is None
        or analysis.completed_at is None
        or not analysis.requirement_refs
        or frozen.analysis != analysis
    ):
        raise ProposalFailure(
            ProposalErrorCode.ANALYSIS_INVALID, "Select an unchanged imported analysis cycle"
        )
    refs: tuple[EntityRevision, ...] = analysis.requirement_refs
    if requirement_ref is not None and requirement_ref not in refs:
        raise ProposalFailure(
            ProposalErrorCode.REQUIREMENT_CONFLICT,
            "Select a requirement revision from the imported analysis",
        )
    _validate_imported_requirements(current, frozen, refs)
    return refs


def _validate_imported_requirements(
    current: ArchitectureModel, frozen: ArchitectureModel, refs: tuple[EntityRevision, ...]
) -> None:
    current_requirements: dict[UUID, Requirement] = {item.id: item for item in current.requirements}
    frozen_requirements: dict[UUID, Requirement] = {item.id: item for item in frozen.requirements}
    ref: EntityRevision
    for ref in refs:
        requirement: Requirement | None = current_requirements.get(ref.id)
        if (
            requirement is None
            or requirement.revision != ref.revision
            or requirement != frozen_requirements.get(ref.id)
        ):
            raise ProposalFailure(
                ProposalErrorCode.REQUIREMENT_CONFLICT,
                "Imported requirement content or evidence changed",
            )


def _validate_linked_questions(analysis: AnalysisSnapshot, requirement_ref: EntityRevision) -> None:
    if any(
        question.mandatory_conflict is not None
        and not question.mandatory_conflict_resolved
        and requirement_ref.id in question.requirement_ids
        for question in analysis.questions
    ):
        raise ProposalFailure(
            ProposalErrorCode.RULE_CONFLICT,
            "Resolve the mandatory conflict linked to this requirement",
        )
    if any(
        question.status == "open" and requirement_ref.id in question.requirement_ids
        for question in analysis.questions
    ):
        raise ProposalFailure(
            ProposalErrorCode.QUESTION_OPEN,
            "Resolve and import the open question linked to this requirement",
        )


def validate_selected_basis(
    model: ArchitectureModel,
    task_id: UUID,
    requirement_ref: EntityRevision | None,
    view_id: UUID | None,
) -> None:
    if view_id is not None and not any(
        view.id == view_id and view.name.strip() for view in model.views
    ):
        raise ProposalFailure(
            ProposalErrorCode.VIEW_UNAVAILABLE, "Select an existing named logical view"
        )
    if requirement_ref is None or model.analysis is None:
        return
    _validate_linked_questions(model.analysis, requirement_ref)
    assignment_id: UUID = uuid5(task_id, f"component-responsibility/v1/{requirement_ref.id}")
    if any(
        decision.id == assignment_id
        and decision.status == DecisionStatus.ACCEPTED
        and decision.requirement_refs != (requirement_ref,)
        for decision in model.decisions
    ):
        raise ProposalFailure(
            ProposalErrorCode.DECISION_CONFLICT,
            "The accepted responsibility assignment requires a separate review",
        )
