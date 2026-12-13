from enum import StrEnum

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure


class ProposalErrorCode(StrEnum):
    DRAFT_BASE_CONFLICT = "draft_base_conflict"
    DRAFT_VERSION_CONFLICT = "draft_version_conflict"
    GIT_HEAD_CONFLICT = "git_head_conflict"
    ANALYSIS_INVALID = "proposal_analysis_invalid"
    BASE_CHANGED = "proposal_base_changed"
    BASE_PENDING = "proposal_base_pending"
    BASE_UNAVAILABLE = "proposal_base_unavailable"
    DECISION_CONFLICT = "proposal_decision_conflict"
    DRAFT_INVALID = "proposal_draft_invalid"
    DRAFT_MISSING = "proposal_draft_missing"
    OPERATION_CONFLICT = "proposal_operation_conflict"
    QUESTION_OPEN = "proposal_question_open"
    REASON_REQUIRED = "proposal_reason_required"
    REQUIREMENT_CONFLICT = "proposal_requirement_conflict"
    INVALID_SELECTION = "proposal_invalid_selection"
    REVIEW_CONFLICT = "proposal_review_conflict"
    REVISION_CONFLICT = "proposal_revision_conflict"
    RULE_CONFLICT = "proposal_rule_conflict"
    SCOPE_MISMATCH = "proposal_scope_mismatch"
    SNAPSHOT_CORRUPT = "proposal_snapshot_corrupt"
    STATE_CONFLICT = "proposal_state_conflict"
    VIEW_UNAVAILABLE = "proposal_view_unavailable"
    SOURCE_PIN_UNVERIFIABLE = "source_pin_unverifiable"


class ProposalFailure(ArchitectureFailure):
    def __init__(self, code: ProposalErrorCode, message: str) -> None:
        super().__init__(code, message)
        self.code: ProposalErrorCode = code


class DraftVersionConflict(ProposalFailure):
    def __init__(self, message: str) -> None:
        super().__init__(ProposalErrorCode.DRAFT_VERSION_CONFLICT, message)


class ProposalBaseChanged(ProposalFailure):
    def __init__(self) -> None:
        super().__init__(
            ProposalErrorCode.BASE_CHANGED,
            "Изменились Git HEAD или основания черновика. Требуется повторное рассмотрение.",
        )


class ProposalReasonRequired(ProposalFailure):
    def __init__(self) -> None:
        super().__init__(ProposalErrorCode.REASON_REQUIRED, "Укажите причину отклонения")
