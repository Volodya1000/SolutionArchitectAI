from enum import StrEnum


class RefinementConflictCode(StrEnum):
    REVIEW_CHANGED = "refinement_review_changed"
    BASIS_CHANGED = "refinement_basis_changed"
    SUPPORT_MISSING = "refinement_support_missing"
    GENERATION_FAILED = "refinement_generation_failed"
