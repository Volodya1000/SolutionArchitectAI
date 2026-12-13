from typing import Final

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

EXTRACTION_CONTEXT_CONTRACT_VERSION: Final[str] = "adaptive-context-1"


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


def supports_pipeline_resume(versions: ExtractionPipelineVersions | None) -> bool:
    current: ExtractionPipelineVersions = current_extraction_pipeline_versions()
    legacy: ExtractionPipelineVersions = ExtractionPipelineVersions(
        extraction_prompt_version="extract-5",
        extraction_contract_version="requirements-1",
        clarification_prompt_version="clarify-5",
        clarification_contract_version="clarification-1",
        clarification_review_prompt_version="clarify-review-2",
        conflict_assessment_prompt_version="conflict-assessment-1",
        structured_prompt_version="structured-4",
        extraction_context_contract_version="adaptive-context-1",
    )
    previous_p04: ExtractionPipelineVersions = ExtractionPipelineVersions(
        extraction_prompt_version="extract-12",
        extraction_contract_version="requirements-4",
        clarification_prompt_version="clarify-11",
        clarification_contract_version="clarification-1",
        clarification_review_prompt_version="clarify-review-10",
        conflict_assessment_prompt_version="conflict-assessment-2",
        structured_prompt_version="structured-4",
        extraction_context_contract_version="adaptive-context-1",
    )
    previous_selection: ExtractionPipelineVersions = ExtractionPipelineVersions(
        extraction_prompt_version="extract-13",
        extraction_contract_version="requirements-5",
        clarification_prompt_version="clarify-12",
        clarification_contract_version="clarification-2",
        clarification_review_prompt_version="clarify-review-12",
        conflict_assessment_prompt_version="conflict-assessment-2",
        structured_prompt_version="structured-4",
        extraction_context_contract_version="adaptive-context-1",
    )
    first_selection: ExtractionPipelineVersions = previous_selection.model_copy(
        update={"clarification_review_prompt_version": "clarify-review-11"}
    )
    previous: ExtractionPipelineVersions = previous_p04_selection()
    previous_metadata: ExtractionPipelineVersions = previous.model_copy(
        update={
            "conflict_assessment_prompt_version": "conflict-assessment-2",
            "extraction_prompt_version": "extract-14",
            "extraction_contract_version": "requirements-5",
            "clarification_prompt_version": "clarify-12",
            "clarification_review_prompt_version": "clarify-review-12",
        }
    )
    previous_authority: ExtractionPipelineVersions = previous.model_copy(
        update={
            "conflict_assessment_prompt_version": "conflict-assessment-2",
            "extraction_prompt_version": "extract-14",
            "extraction_contract_version": "requirements-5",
            "clarification_prompt_version": "clarify-12",
            "clarification_review_prompt_version": "clarify-review-13",
        }
    )
    previous_compact: ExtractionPipelineVersions = previous.model_copy(
        update={
            "conflict_assessment_prompt_version": "conflict-assessment-2",
            "extraction_prompt_version": "extract-14",
            "extraction_contract_version": "requirements-5",
            "clarification_review_prompt_version": "clarify-review-14",
        }
    )
    previous_coherent: ExtractionPipelineVersions = previous.model_copy(
        update={
            "conflict_assessment_prompt_version": "conflict-assessment-2",
            "extraction_prompt_version": "extract-15",
            "extraction_contract_version": "requirements-6",
            "clarification_review_prompt_version": "clarify-review-15",
        }
    )
    previous_prefix: ExtractionPipelineVersions = previous.model_copy(
        update={
            "clarification_review_prompt_version": "clarify-review-16",
            "conflict_assessment_prompt_version": "conflict-assessment-2",
        }
    )
    return versions in (
        current,
        current.model_copy(
            update={
                "extraction_prompt_version": "extract-17",
                "clarification_prompt_version": "clarify-14",
            }
        ),
        previous,
        legacy,
        previous_p04,
        previous_selection,
        first_selection,
        previous_metadata,
        previous_authority,
        previous_compact,
        previous_coherent,
        previous_prefix,
    )


def previous_p04_selection() -> ExtractionPipelineVersions:
    return ExtractionPipelineVersions(
        extraction_prompt_version="extract-16",
        extraction_contract_version="requirements-7",
        clarification_prompt_version="clarify-13",
        clarification_contract_version="clarification-2",
        clarification_review_prompt_version="clarify-review-17",
        conflict_assessment_prompt_version="conflict-assessment-3",
        structured_prompt_version="structured-4",
        extraction_context_contract_version="adaptive-context-1",
    )
