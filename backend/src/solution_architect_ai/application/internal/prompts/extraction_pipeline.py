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
    shared_contracts: set[str] = {
        "clarification_contract_version",
        "structured_prompt_version",
        "extraction_context_contract_version",
    }
    return versions == current or (
        versions == legacy
        and current.extraction_contract_version in {"requirements-1", "requirements-3"}
        and current.model_dump(include=shared_contracts)
        == legacy.model_dump(include=shared_contracts)
    )
