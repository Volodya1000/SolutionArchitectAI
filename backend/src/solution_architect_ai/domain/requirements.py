from enum import StrEnum


class RequirementCategory(StrEnum):
    FUNCTIONAL = "functional"
    NON_FUNCTIONAL = "non_functional"
    BUSINESS_GOAL = "business_goal"
    SYSTEM_BOUNDARY = "system_boundary"
    STAKEHOLDER = "stakeholder"
    DATA = "data"
    CONSTRAINT = "constraint"
    GAP = "gap"
    CONTRADICTION = "contradiction"


class EvidenceStatus(StrEnum):
    VERIFIED = "verified"
    UNVERIFIED = "unverified"


class RequirementStatus(StrEnum):
    NEEDS_REVIEW = "needs_review"
    ACCEPTED = "accepted"
    DOCUMENTARY_INPUT = "Задано входными требованиями"


class CoverageWarning(StrEnum):
    PDF_LAYOUT_REVIEW = "pdf_layout_and_tables_require_manual_review"
    CROSS_PART_REVIEW = "cross_part_semantic_review_required"
