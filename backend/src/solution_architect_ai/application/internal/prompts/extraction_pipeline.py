from typing import Final, NamedTuple

from solution_architect_ai.application.internal.prompts.clarification_prompt import (
    CONTRACT_VERSION as CLARIFICATION_CONTRACT_VERSION,
)
from solution_architect_ai.application.internal.prompts.clarification_prompt import (
    PROMPT_VERSION as CLARIFICATION_PROMPT_VERSION,
)
from solution_architect_ai.application.internal.prompts.clarification_review_prompt import (
    PROMPT_VERSION as CLARIFICATION_REVIEW_PROMPT_VERSION,
)
from solution_architect_ai.application.internal.prompts.conflict_assessment_prompt import (
    CONFLICT_ASSESSMENT_PROMPT_VERSION,
)
from solution_architect_ai.application.internal.prompts.extraction_prompt import (
    CONTRACT_VERSION as EXTRACTION_CONTRACT_VERSION,
)
from solution_architect_ai.application.internal.prompts.extraction_prompt import (
    PROMPT_VERSION as EXTRACTION_PROMPT_VERSION,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    PROMPT_VERSION as STRUCTURED_PROMPT_VERSION,
)
from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)
from solution_architect_ai.application.models.outbound.structured_models import Renderer

EXTRACTION_CONTEXT_CONTRACT_VERSION: Final[str] = "adaptive-context-2"


def current_extraction_pipeline_versions() -> ExtractionPipelineVersions:
    return ExtractionPipelineVersions(
        extraction_prompt_version=EXTRACTION_PROMPT_VERSION,
        extraction_contract_version=EXTRACTION_CONTRACT_VERSION,
        clarification_prompt_version=CLARIFICATION_PROMPT_VERSION,
        clarification_contract_version=CLARIFICATION_CONTRACT_VERSION,
        clarification_review_prompt_version=CLARIFICATION_REVIEW_PROMPT_VERSION,
        conflict_assessment_prompt_version=CONFLICT_ASSESSMENT_PROMPT_VERSION,
        structured_prompt_version=STRUCTURED_PROMPT_VERSION,
        extraction_context_contract_version=EXTRACTION_CONTEXT_CONTRACT_VERSION,
    )


class Pipeline(NamedTuple):
    """An immutable release. The complete tuple is the persisted pipeline ID."""

    extraction: str
    requirements: str
    questions: str
    clarification: str
    review: str
    conflict: str
    renderer: str = "structured-4"
    builder: str = "adaptive-context-1"

    def versions(self) -> ExtractionPipelineVersions:
        return ExtractionPipelineVersions(
            extraction_prompt_version=self.extraction,
            extraction_contract_version=self.requirements,
            clarification_prompt_version=self.questions,
            clarification_contract_version=self.clarification,
            clarification_review_prompt_version=self.review,
            conflict_assessment_prompt_version=self.conflict,
            structured_prompt_version=self.renderer,
            extraction_context_contract_version=self.builder,
        )


_P04_SELECTION: Final = Pipeline(
    "extract-16",
    "requirements-7",
    "clarify-13",
    "clarification-2",
    "clarify-review-17",
    "conflict-assessment-3",
)
HISTORICAL: Final = (
    Pipeline(
        "extract-5",
        "requirements-1",
        "clarify-5",
        "clarification-1",
        "clarify-review-2",
        "conflict-assessment-1",
    ),
    Pipeline(
        "extract-12",
        "requirements-4",
        "clarify-11",
        "clarification-1",
        "clarify-review-10",
        "conflict-assessment-2",
    ),
    Pipeline(
        "extract-13",
        "requirements-5",
        "clarify-12",
        "clarification-2",
        "clarify-review-11",
        "conflict-assessment-2",
    ),
    Pipeline(
        "extract-13",
        "requirements-5",
        "clarify-12",
        "clarification-2",
        "clarify-review-12",
        "conflict-assessment-2",
    ),
    Pipeline(
        "extract-14",
        "requirements-5",
        "clarify-12",
        "clarification-2",
        "clarify-review-12",
        "conflict-assessment-2",
    ),
    Pipeline(
        "extract-14",
        "requirements-5",
        "clarify-12",
        "clarification-2",
        "clarify-review-13",
        "conflict-assessment-2",
    ),
    Pipeline(
        "extract-14",
        "requirements-5",
        "clarify-13",
        "clarification-2",
        "clarify-review-14",
        "conflict-assessment-2",
    ),
    Pipeline(
        "extract-15",
        "requirements-6",
        "clarify-13",
        "clarification-2",
        "clarify-review-15",
        "conflict-assessment-2",
    ),
    Pipeline(
        "extract-16",
        "requirements-7",
        "clarify-13",
        "clarification-2",
        "clarify-review-16",
        "conflict-assessment-2",
    ),
    _P04_SELECTION,
    Pipeline(
        "extract-17",
        "requirements-8",
        "clarify-14",
        "clarification-2",
        "clarify-review-18",
        "conflict-assessment-4",
    ),
    Pipeline(
        "extract-18",
        "requirements-8",
        "clarify-15",
        "clarification-2",
        "clarify-review-18",
        "conflict-assessment-4",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-16",
        "clarification-2",
        "clarify-review-19",
        "conflict-assessment-5",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-17",
        "clarification-2",
        "clarify-review-20",
        "conflict-assessment-5",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-18",
        "clarification-2",
        "clarify-review-20",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-19",
        "clarification-3",
        "clarify-review-20",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-20",
        "clarification-4",
        "clarify-review-21",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-21",
        "clarification-5",
        "clarify-review-21",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-22",
        "clarification-6",
        "clarify-review-22",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-23",
        "clarification-6",
        "clarify-review-23",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-23",
        "clarification-7",
        "clarify-review-23",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-23",
        "clarification-8",
        "clarify-review-23",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-24",
        "clarification-8",
        "clarify-review-24",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-25",
        "clarification-8",
        "clarify-review-24",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-26",
        "clarification-8",
        "clarify-review-25",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
    Pipeline(
        "extract-19",
        "requirements-8",
        "clarify-27",
        "clarification-8",
        "clarify-review-26",
        "conflict-assessment-6",
        "structured-5",
        "adaptive-context-2",
    ),
)


def supports_pipeline_resume(versions: ExtractionPipelineVersions | None) -> bool:
    return versions is not None and (
        versions == current_extraction_pipeline_versions()
        or any(versions == release.versions() for release in HISTORICAL)
    )


def previous_p04_selection() -> ExtractionPipelineVersions:
    return _P04_SELECTION.versions()


def extraction_renderer(version: str) -> Renderer:
    """Resolve isolated replay only when the choice is unambiguous."""
    renderers: set[str] = {row.renderer for row in HISTORICAL if row.extraction == version}
    if version == EXTRACTION_PROMPT_VERSION:
        renderers.add(STRUCTURED_PROMPT_VERSION)
    if len(renderers) != 1:
        raise ValueError("expected_one_extraction_renderer")
    return Renderer(renderers.pop())


def context_builder_version(version: str, renderer: Renderer) -> str:
    builders: set[str] = {
        row.builder for row in HISTORICAL if row.extraction == version and row.renderer == renderer
    }
    if version == EXTRACTION_PROMPT_VERSION and renderer == STRUCTURED_PROMPT_VERSION:
        builders.add(EXTRACTION_CONTEXT_CONTRACT_VERSION)
    if len(builders) != 1:
        raise ValueError("expected_one_extraction_builder")
    return builders.pop()
