"""Immutable text revisions and the contracts each was authored against."""

from dataclasses import dataclass
from enum import StrEnum
from hashlib import sha256
from typing import Final

from solution_architect_ai.application.internal.prompts import (
    clarification_prompt,
    clarification_review_prompt,
    conflict_assessment_prompt,
    extraction_prompt,
    legacy_revisions,
    p04_revisions,
    release_revisions,
)
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)


@dataclass(frozen=True)
class PromptRevision:
    version: str
    text: str

    @property
    def text_hash(self) -> str:
        return sha256(self.text.encode()).hexdigest()


class FragmentFormat(StrEnum):
    PLAIN = "plain"
    PRIMARY = "primary"
    SELECTION = "selection"
    HEADING = "heading"
    LINES = "lines"


@dataclass(frozen=True)
class ExtractionRevision(PromptRevision):
    output: str
    fragments: FragmentFormat


class QuestionFormat(StrEnum):
    LEGACY = "legacy"
    QUOTES = "quotes"
    SELECTION = "selection"
    COMPACT = "compact"
    VERBATIM = "verbatim"

    @property
    def selection(self) -> bool:
        return self not in {QuestionFormat.LEGACY, QuestionFormat.QUOTES}


class ReviewOutput(StrEnum):
    VERDICT = "verdict"
    QUESTION = "question"
    DECISION = "decision"
    FROZEN = "frozen"
    AUTHORITY = "authority"
    CHECKS = "checks"


class ReviewInput(StrEnum):
    ORIGINAL = "original"
    RANGES = "ranges"
    SUBJECT = "subject"
    COMPACT = "compact"
    DENSE = "dense"


class ConflictOrder(StrEnum):
    AFTER = "after"
    PRE_BIND = "pre_bind"
    PRE_ASSESS = "pre_assess"


@dataclass(frozen=True)
class ReviewRevision(PromptRevision):
    inputs: ReviewInput
    output: ReviewOutput
    order: ConflictOrder = ConflictOrder.AFTER
    diagnostics: bool = False
    reassess_uncertain: bool = False
    include_choice: bool = False

    @property
    def ranges(self) -> bool:
        return self.inputs in {ReviewInput.RANGES, ReviewInput.DENSE}

    @property
    def subject(self) -> bool:
        return self.inputs in {ReviewInput.SUBJECT, ReviewInput.COMPACT, ReviewInput.DENSE}

    @property
    def compact(self) -> bool:
        return self.inputs in {ReviewInput.COMPACT, ReviewInput.DENSE}

    @property
    def frozen(self) -> bool:
        return self.output in {ReviewOutput.FROZEN, ReviewOutput.AUTHORITY, ReviewOutput.CHECKS}

    @property
    def source_choice(self) -> bool:
        return self.order == ConflictOrder.PRE_ASSESS or self.output == ReviewOutput.CHECKS


class ConflictFormat(StrEnum):
    QUOTES = "quotes"
    SELECTION = "selection"
    DECISIONS = "decisions"


@dataclass(frozen=True)
class QuestionRevision(PromptRevision):
    inputs: QuestionFormat
    check_rows: bool = False
    separate_conflicts: bool = False
    classify_result: bool = False
    bind_result: bool = False


@dataclass(frozen=True)
class ConflictRevision(PromptRevision):
    inputs: ConflictFormat


EXTRACTIONS: Final = (
    ExtractionRevision(
        "extract-5", legacy_revisions.EXTRACTION_5, "requirements-1", FragmentFormat.PLAIN
    ),
    ExtractionRevision(
        "extract-12", p04_revisions.EXTRACTION_12, "requirements-4", FragmentFormat.PRIMARY
    ),
    ExtractionRevision(
        "extract-13", p04_revisions.EXTRACTION_13, "requirements-5", FragmentFormat.SELECTION
    ),
    ExtractionRevision(
        "extract-14", p04_revisions.EXTRACTION_14, "requirements-5", FragmentFormat.HEADING
    ),
    ExtractionRevision(
        "extract-15", p04_revisions.EXTRACTION_15, "requirements-6", FragmentFormat.HEADING
    ),
    ExtractionRevision(
        "extract-16", p04_revisions.EXTRACTION_16, "requirements-7", FragmentFormat.HEADING
    ),
    ExtractionRevision(
        "extract-17", p04_revisions.EXTRACTION_17, "requirements-8", FragmentFormat.HEADING
    ),
    ExtractionRevision(
        "extract-18", release_revisions.EXTRACTION_18, "requirements-8", FragmentFormat.LINES
    ),
    ExtractionRevision(
        extraction_prompt.PROMPT_VERSION,
        extraction_prompt.SYSTEM_PROMPT,
        extraction_prompt.CONTRACT_VERSION,
        FragmentFormat.LINES,
    ),
)
QUESTIONS: Final = (
    QuestionRevision("clarify-5", legacy_revisions.CLARIFICATION_5, QuestionFormat.LEGACY),
    QuestionRevision("clarify-11", p04_revisions.CLARIFICATION_11, QuestionFormat.QUOTES),
    QuestionRevision("clarify-12", p04_revisions.CLARIFICATION_12, QuestionFormat.SELECTION),
    QuestionRevision("clarify-13", p04_revisions.CLARIFICATION_13, QuestionFormat.COMPACT),
    QuestionRevision("clarify-14", p04_revisions.CLARIFICATION_14, QuestionFormat.VERBATIM),
    QuestionRevision("clarify-15", release_revisions.CLARIFICATION_15, QuestionFormat.VERBATIM),
    QuestionRevision("clarify-16", release_revisions.CLARIFICATION_16, QuestionFormat.VERBATIM),
    QuestionRevision("clarify-17", release_revisions.CLARIFICATION_17, QuestionFormat.VERBATIM),
    QuestionRevision("clarify-18", release_revisions.CLARIFICATION_18, QuestionFormat.VERBATIM),
    QuestionRevision(
        "clarify-19", release_revisions.CLARIFICATION_19, QuestionFormat.VERBATIM, check_rows=True
    ),
    QuestionRevision(
        "clarify-20",
        release_revisions.CLARIFICATION_20,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
    ),
    QuestionRevision(
        "clarify-21",
        release_revisions.CLARIFICATION_21,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        classify_result=True,
    ),
    QuestionRevision(
        "clarify-22",
        release_revisions.CLARIFICATION_22,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        bind_result=True,
    ),
    QuestionRevision(
        "clarify-23",
        release_revisions.CLARIFICATION_23,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        bind_result=True,
    ),
    QuestionRevision(
        "clarify-24",
        release_revisions.CLARIFICATION_24,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        bind_result=True,
    ),
    QuestionRevision(
        "clarify-25",
        release_revisions.CLARIFICATION_25,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        bind_result=True,
    ),
    QuestionRevision(
        "clarify-26",
        release_revisions.CLARIFICATION_26,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        bind_result=True,
    ),
    QuestionRevision(
        "clarify-27",
        release_revisions.CLARIFICATION_27,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        bind_result=True,
    ),
    QuestionRevision(
        clarification_prompt.PROMPT_VERSION,
        clarification_prompt.SYSTEM_PROMPT,
        QuestionFormat.VERBATIM,
        check_rows=True,
        separate_conflicts=True,
        bind_result=True,
    ),
)
REVIEWS: Final = (
    ReviewRevision(
        "clarify-review-2",
        legacy_revisions.SOURCE_REVIEW_2,
        ReviewInput.ORIGINAL,
        ReviewOutput.VERDICT,
    ),
    ReviewRevision(
        "clarify-review-10",
        p04_revisions.SOURCE_REVIEW_10,
        ReviewInput.ORIGINAL,
        ReviewOutput.QUESTION,
    ),
    ReviewRevision(
        "clarify-review-11",
        p04_revisions.SOURCE_REVIEW_11,
        ReviewInput.RANGES,
        ReviewOutput.DECISION,
    ),
    ReviewRevision(
        "clarify-review-12",
        p04_revisions.SOURCE_REVIEW_12,
        ReviewInput.ORIGINAL,
        ReviewOutput.FROZEN,
    ),
    ReviewRevision(
        "clarify-review-13",
        p04_revisions.SOURCE_REVIEW_13,
        ReviewInput.SUBJECT,
        ReviewOutput.AUTHORITY,
    ),
    ReviewRevision(
        "clarify-review-14",
        p04_revisions.SOURCE_REVIEW_14,
        ReviewInput.COMPACT,
        ReviewOutput.AUTHORITY,
    ),
    ReviewRevision(
        "clarify-review-15",
        p04_revisions.SOURCE_REVIEW_15,
        ReviewInput.DENSE,
        ReviewOutput.AUTHORITY,
        ConflictOrder.PRE_BIND,
    ),
    ReviewRevision(
        "clarify-review-16",
        p04_revisions.SOURCE_REVIEW_16,
        ReviewInput.DENSE,
        ReviewOutput.AUTHORITY,
        ConflictOrder.PRE_BIND,
        diagnostics=True,
    ),
    ReviewRevision(
        "clarify-review-17",
        p04_revisions.SOURCE_REVIEW_17,
        ReviewInput.DENSE,
        ReviewOutput.AUTHORITY,
        ConflictOrder.PRE_ASSESS,
        diagnostics=True,
    ),
    ReviewRevision(
        "clarify-review-18",
        release_revisions.SOURCE_REVIEW_18,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
    ),
    ReviewRevision(
        "clarify-review-19",
        release_revisions.SOURCE_REVIEW_19,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
    ),
    ReviewRevision(
        "clarify-review-20",
        release_revisions.SOURCE_REVIEW_20,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
        reassess_uncertain=True,
    ),
    ReviewRevision(
        "clarify-review-21",
        release_revisions.SOURCE_REVIEW_21,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
        reassess_uncertain=True,
        include_choice=True,
    ),
    ReviewRevision(
        "clarify-review-22",
        release_revisions.SOURCE_REVIEW_22,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
        reassess_uncertain=True,
        include_choice=True,
    ),
    ReviewRevision(
        "clarify-review-23",
        release_revisions.SOURCE_REVIEW_23,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
        reassess_uncertain=True,
        include_choice=True,
    ),
    ReviewRevision(
        "clarify-review-24",
        release_revisions.SOURCE_REVIEW_24,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
        reassess_uncertain=True,
        include_choice=True,
    ),
    ReviewRevision(
        "clarify-review-25",
        release_revisions.SOURCE_REVIEW_25,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
        reassess_uncertain=True,
        include_choice=True,
    ),
    ReviewRevision(
        clarification_review_prompt.PROMPT_VERSION,
        clarification_review_prompt.SOURCE_REVIEW_PROMPT,
        ReviewInput.DENSE,
        ReviewOutput.CHECKS,
        reassess_uncertain=True,
        include_choice=True,
    ),
)
CONFLICTS: Final = (
    ConflictRevision(
        "conflict-assessment-1", legacy_revisions.CONFLICT_ASSESSMENT_1, ConflictFormat.QUOTES
    ),
    ConflictRevision(
        "conflict-assessment-2", p04_revisions.CONFLICT_ASSESSMENT_2, ConflictFormat.QUOTES
    ),
    ConflictRevision(
        "conflict-assessment-3", p04_revisions.CONFLICT_ASSESSMENT_3, ConflictFormat.SELECTION
    ),
    ConflictRevision(
        "conflict-assessment-4", release_revisions.CONFLICT_ASSESSMENT_4, ConflictFormat.DECISIONS
    ),
    ConflictRevision(
        "conflict-assessment-5", release_revisions.CONFLICT_ASSESSMENT_5, ConflictFormat.DECISIONS
    ),
    ConflictRevision(
        conflict_assessment_prompt.CONFLICT_ASSESSMENT_PROMPT_VERSION,
        conflict_assessment_prompt.CONFLICT_ASSESSMENT_PROMPT,
        ConflictFormat.DECISIONS,
    ),
)


def _select[T: PromptRevision](versions: tuple[T, ...], version: str) -> T:
    for item in versions:
        if item.version == version:
            return item
    raise ValueError("unsupported_prompt_revision")


def extraction_revision(version: str | None = None) -> ExtractionRevision:
    return _select(EXTRACTIONS, extraction_prompt.PROMPT_VERSION if version is None else version)


def clarification_revision(version: str | None = None) -> QuestionRevision:
    return _select(QUESTIONS, clarification_prompt.PROMPT_VERSION if version is None else version)


def source_review_revision(version: str | None = None) -> ReviewRevision:
    return _select(
        REVIEWS, clarification_review_prompt.PROMPT_VERSION if version is None else version
    )


def conflict_assessment_revision(version: str | None = None) -> ConflictRevision:
    return _select(
        CONFLICTS,
        conflict_assessment_prompt.CONFLICT_ASSESSMENT_PROMPT_VERSION
        if version is None
        else version,
    )


# Unversioned stand-alone contexts predate selection. Never infer a saved run
# from these defaults. Persisted executions must pass the full pipeline check.
def questions_contract(versions: ExtractionPipelineVersions | None) -> QuestionRevision:
    return _select(
        QUESTIONS, (versions.clarification_prompt_version if versions else None) or "clarify-11"
    )


def preserves_table_quotes(versions: ExtractionPipelineVersions | None) -> bool:
    return versions is not None and versions.clarification_contract_version in {
        "clarification-7",
        "clarification-8",
    }


def prioritizes_bound_result(versions: ExtractionPipelineVersions | None) -> bool:
    return versions is not None and versions.clarification_contract_version == "clarification-8"


def review_contract(versions: ExtractionPipelineVersions | None) -> ReviewRevision:
    return _select(
        REVIEWS,
        (versions.clarification_review_prompt_version if versions else None) or "clarify-review-10",
    )


def conflict_contract(versions: ExtractionPipelineVersions | None) -> ConflictRevision:
    return _select(
        CONFLICTS,
        (versions.conflict_assessment_prompt_version if versions else None)
        or "conflict-assessment-2",
    )


def labels_provenance(version: str) -> bool:
    # Reading completed records must also work for versions outside the resume registry.
    return not any(
        item.version == version and item.inputs == QuestionFormat.LEGACY for item in QUESTIONS
    )
