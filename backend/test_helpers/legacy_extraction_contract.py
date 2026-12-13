"""Frozen normalized-record fixtures use the supported historical P04 wire contract."""

import pytest

from solution_architect_ai.application.models.inbound.extraction_pipeline_models import (
    ExtractionPipelineVersions,
)
from solution_architect_ai.persistence.extractions import extraction_store


def pin_quote_contract(monkeypatch: pytest.MonkeyPatch) -> None:
    """Recovery must still exercise the historical free-quote schema that can fail this way."""
    versions: ExtractionPipelineVersions = ExtractionPipelineVersions(
        extraction_prompt_version="extract-12",
        extraction_contract_version="requirements-4",
        clarification_prompt_version="clarify-11",
        clarification_contract_version="clarification-1",
        clarification_review_prompt_version="clarify-review-10",
        conflict_assessment_prompt_version="conflict-assessment-2",
        structured_prompt_version="structured-4",
        extraction_context_contract_version="adaptive-context-1",
    )
    monkeypatch.setattr(extraction_store, "PROMPT_VERSION", "extract-12")
    monkeypatch.setattr(extraction_store, "CONTRACT_VERSION", "requirements-4")
    monkeypatch.setattr(extraction_store, "current_extraction_pipeline_versions", lambda: versions)
