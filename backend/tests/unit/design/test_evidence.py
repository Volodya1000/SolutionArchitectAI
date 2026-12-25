from dataclasses import replace

import pytest
from pydantic import ValidationError

from backend.test_helpers.design_catalogue import (
    alias_for,
    context_fixture,
    identifier,
    model_fixture,
    response_fixture,
)
from solution_architect_ai.application.internal.architecture.review.response_validation import (
    validate_design,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    CandidateAssessment,
    DesignCitation,
    DesignClaim,
    DesignNeedsInput,
    DesignProposal,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from solution_architect_ai.domain.architecture.model import (
    ArchitectureModel,
    Provenance,
)


@pytest.mark.parametrize("field", ["commands", "shell", "extra"])
def test_schema_forbids_unbounded_operations_and_unknown_fields(field: str) -> None:
    response: DesignResponse = response_fixture(context_fixture())
    payload: dict[str, object] = response.model_dump()
    result: object = payload["result"]
    assert isinstance(result, dict)
    result[field] = "arbitrary operation"
    with pytest.raises(ValidationError, match="extra_forbidden"):
        DesignResponse.model_validate(payload)


def test_schema_rejects_blank_text_and_unknown_discriminators() -> None:
    with pytest.raises(ValidationError):
        DesignNeedsInput(
            tag="needs_input",
            question="  ",
            gap="missing responsibility",
            dependent_decision="Choose component",
            available_evidence=(),
        )
    with pytest.raises(ValidationError, match="union_tag_invalid"):
        DesignResponse.model_validate({"result": {"tag": "execute"}})


def test_citations_preserve_exact_source_whitespace_and_reject_blank_quotes() -> None:
    citation: DesignCitation = DesignCitation(ref="R1", quote="  source text\n")
    assert citation.quote == "  source text\n"
    with pytest.raises(ValidationError):
        DesignCitation(ref="R1", quote="  ")


def test_component_name_is_not_a_documented_responsibility() -> None:
    base: ArchitectureModel = model_fixture()
    base = replace(
        base,
        objects=tuple(
            replace(
                item,
                name="Load sales daily.",
                attributes=(),
                provenance=Provenance("manual", "architect"),
            )
            if item.id == identifier("component")
            else item
            for item in base.objects
        ),
    )
    context: DesignContext = context_fixture(base)
    with pytest.raises(EvidenceValidationFailure, match="responsibility"):
        validate_design(response_fixture(context), context)


def test_reuse_must_cite_the_selected_components_explicit_responsibility_fact() -> None:
    context: DesignContext = context_fixture()
    response: DesignResponse = response_fixture(context)
    assert isinstance(response.result, DesignProposal)
    requirement_only: DesignClaim = DesignClaim(
        statement="Assignment is suitable.",
        evidence=(
            DesignCitation(
                ref=alias_for(context, SubjectKind.REQUIREMENT, "req"), quote="Load sales daily."
            ),
        ),
    )
    response = response.model_copy(
        update={
            "result": response.result.model_copy(
                update={
                    "rationale": requirement_only,
                    "considered_candidates": [
                        CandidateAssessment(
                            existing_ref=alias_for(context, SubjectKind.OBJECT, "component"),
                            reason=requirement_only,
                        )
                    ],
                }
            )
        }
    )
    with pytest.raises(EvidenceValidationFailure, match="responsibility"):
        validate_design(response, context)


def test_claim_quotes_cannot_be_borrowed_from_a_different_alias() -> None:
    context: DesignContext = context_fixture()
    response: DesignResponse = response_fixture(context)
    assert isinstance(response.result, DesignProposal)
    wrong: DesignCitation = DesignCitation(
        ref=alias_for(context, SubjectKind.OBJECT, "other"), quote="Load sales daily."
    )
    response = response.model_copy(
        update={
            "result": response.result.model_copy(
                update={
                    "rationale": DesignClaim(statement="Incorrect attribution", evidence=(wrong,))
                }
            )
        }
    )
    with pytest.raises(EvidenceValidationFailure, match="quote"):
        validate_design(response, context)
