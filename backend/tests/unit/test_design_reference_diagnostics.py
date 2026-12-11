import pytest

from solution_architect_ai.application.internal.architecture.design.design_references import (
    DesignReferenceResolver,
)
from solution_architect_ai.application.internal.models.design_context_models import DesignContext
from solution_architect_ai.application.internal.validation.validation_errors import (
    EvidenceValidationFailure,
)
from solution_architect_ai.domain.architecture.model import ObjectKind
from tools.design_evaluation.dataset import EvaluationCase, load_dataset
from tools.design_evaluation.runner import case_context


def test_source_alias_diagnostic_names_field_value_actual_and_expected_kind() -> None:
    case: EvaluationCase = load_dataset().cases[1]
    context: DesignContext = case_context(case)
    with pytest.raises(EvidenceValidationFailure) as error:
        DesignReferenceResolver(context).resolve_object(
            "S1", field="result.choice.owner_ref", object_kind=ObjectKind.SYSTEM
        )
    assert error.value.field_path == "result.choice.owner_ref"
    assert error.value.reason == "alias=S1 actual=source expected=object.system; wrong_kind_ref"


def test_unknown_alias_is_distinguished_from_a_known_source() -> None:
    context: DesignContext = case_context(load_dataset().cases[1])
    with pytest.raises(EvidenceValidationFailure) as error:
        DesignReferenceResolver(context).resolve_object(
            "C999", field="result.choice.owner_ref", object_kind=ObjectKind.SYSTEM
        )
    assert error.value.field_path == "result.choice.owner_ref"
    assert error.value.reason == "alias=C999 actual=missing expected=object.system; unknown_ref"
