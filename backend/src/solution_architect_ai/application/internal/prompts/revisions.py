from dataclasses import dataclass

from solution_architect_ai.application.internal.prompts import (
    clarification_prompt,
    clarification_review_prompt,
    conflict_assessment_prompt,
    extraction_prompt,
    legacy_revisions,
    p04_revisions,
)


@dataclass(frozen=True)
class PromptRevision:
    version: str
    text: str


def select_revision(
    version: str | None, current: PromptRevision, legacy: PromptRevision
) -> PromptRevision:
    if version is None or version == current.version:
        return current
    if version == legacy.version:
        return legacy
    raise ValueError("unsupported_prompt_revision")


def extraction_revision(version: str | None = None) -> PromptRevision:
    if version == "extract-17":
        return PromptRevision(version, p04_revisions.EXTRACTION_17)
    if version == "extract-16":
        return PromptRevision(version, p04_revisions.EXTRACTION_16)
    if version == "extract-15":
        return PromptRevision(version, p04_revisions.EXTRACTION_15)
    if version == "extract-14":
        return PromptRevision(version, p04_revisions.EXTRACTION_14)
    if version == "extract-13":
        return PromptRevision(version, p04_revisions.EXTRACTION_13)
    if version == "extract-12":
        return PromptRevision(version, p04_revisions.EXTRACTION_12)
    return select_revision(
        version,
        PromptRevision(extraction_prompt.PROMPT_VERSION, extraction_prompt.SYSTEM_PROMPT),
        PromptRevision("extract-5", legacy_revisions.EXTRACTION_5),
    )


def clarification_revision(version: str | None = None) -> PromptRevision:
    if version == "clarify-14":
        return PromptRevision(version, p04_revisions.CLARIFICATION_14)
    if version == "clarify-13":
        return PromptRevision(version, p04_revisions.CLARIFICATION_13)
    if version == "clarify-12":
        return PromptRevision(version, p04_revisions.CLARIFICATION_12)
    if version == "clarify-11":
        return PromptRevision(version, p04_revisions.CLARIFICATION_11)
    return select_revision(
        version,
        PromptRevision(clarification_prompt.PROMPT_VERSION, clarification_prompt.SYSTEM_PROMPT),
        PromptRevision("clarify-5", legacy_revisions.CLARIFICATION_5),
    )


def source_review_revision(version: str | None = None) -> PromptRevision:
    historical: dict[str, str] = {
        "clarify-review-17": p04_revisions.SOURCE_REVIEW_17,
        "clarify-review-16": p04_revisions.SOURCE_REVIEW_16,
        "clarify-review-15": p04_revisions.SOURCE_REVIEW_15,
        "clarify-review-14": p04_revisions.SOURCE_REVIEW_14,
        "clarify-review-13": p04_revisions.SOURCE_REVIEW_13,
        "clarify-review-12": p04_revisions.SOURCE_REVIEW_12,
        "clarify-review-11": p04_revisions.SOURCE_REVIEW_11,
        "clarify-review-10": p04_revisions.SOURCE_REVIEW_10,
    }
    if version is not None and version in historical:
        return PromptRevision(version, historical[version])
    return select_revision(
        version,
        PromptRevision(
            clarification_review_prompt.PROMPT_VERSION,
            clarification_review_prompt.SOURCE_REVIEW_PROMPT,
        ),
        PromptRevision("clarify-review-2", legacy_revisions.SOURCE_REVIEW_2),
    )


def conflict_assessment_revision(version: str | None = None) -> PromptRevision:
    if version == "conflict-assessment-3":
        return PromptRevision(version, p04_revisions.CONFLICT_ASSESSMENT_3)
    if version == "conflict-assessment-2":
        return PromptRevision(version, p04_revisions.CONFLICT_ASSESSMENT_2)
    return select_revision(
        version,
        PromptRevision(
            conflict_assessment_prompt.CONFLICT_ASSESSMENT_PROMPT_VERSION,
            conflict_assessment_prompt.CONFLICT_ASSESSMENT_PROMPT,
        ),
        PromptRevision("conflict-assessment-1", legacy_revisions.CONFLICT_ASSESSMENT_1),
    )
