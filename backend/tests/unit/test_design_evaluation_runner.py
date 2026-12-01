from typing import Final

import pytest
from pydantic import BaseModel

from solution_architect_ai.application.internal.models.design_agent_models import DesignNeedsInput
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from tools.design_evaluation.dataset import EvaluationDataset, load_dataset
from tools.design_evaluation.run_models import EvaluationProfile, EvaluationReport, RunResult
from tools.design_evaluation.runner import evaluate_case, evaluation_report

pytestmark: Final[pytest.MarkDecorator] = pytest.mark.anyio


class EmptyModel:
    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        return StructuredResponse("", "stop")


class NeedsInputModel:
    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        return StructuredResponse(
            '{"result":{"tag":"needs_input","question":"Каковы обязанности компонентов?",'
            '"gap":"Не установлено распределение ответственности",'
            '"dependent_decision":"Выбор компонента","available_evidence":[]}}',
            "stop",
            input_tokens=91,
            output_tokens=17,
        )


def test_validate_only_never_claims_model_or_semantic_success() -> None:
    dataset: EvaluationDataset = load_dataset()
    report: EvaluationReport = evaluation_report(dataset, "a" * 40)
    assert report.mode == "validation_only"
    assert report.semantic_acceptance == "open"
    assert report.model_calls == 0
    assert report.runs == ()
    assert len(report.cases) == 9
    assert report.cases[0].input_sha256 == (
        "ac86f12c21f16adf3fb9491d751594464fc6c74d0811f224dc0c47deb304d3c2"
    )
    assert report.cases[0].pack_sha256 == (
        "66fbf6276d3395b09bcf1ded7a916f88b9247ee3a8474bd3f94d5d11e6c30748"
    )


async def test_empty_content_retains_actual_attempt_and_typed_failure() -> None:
    dataset: EvaluationDataset = load_dataset()
    profile: EvaluationProfile = EvaluationProfile(
        model="test-only", max_requests=1, network_retries=0, correction_retries=0
    )
    result: RunResult = await evaluate_case(dataset.cases[0], profile, EmptyModel(), 1)
    assert result.error_code == "empty_response"
    assert result.model_called
    assert result.application_verdict == "not_run"
    assert len(result.attempts) == 1
    assert result.attempts[0].content == ""
    assert result.attempts[0].error_code == "empty_response"
    assert result.attempts[0].input_tokens is None
    assert result.attempts[0].output_tokens is None
    assert result.manual_assessment == "pending"


async def test_real_production_prompt_and_schema_receive_inputs_without_annotation() -> None:
    dataset: EvaluationDataset = load_dataset()
    result: RunResult = await evaluate_case(
        dataset.cases[4], EvaluationProfile(model="test-only"), NeedsInputModel(), 1
    )
    assert result.error_code is None
    assert result.model_called
    assert result.application_verdict == "needs_input"
    assert result.result is not None
    assert isinstance(result.result.result, DesignNeedsInput)
    messages: str = result.attempts[0].messages_json
    assert dataset.cases[4].input.question in messages
    assert "SECRET_EXPECTED_VERDICT" not in messages
    assert "required_reactions" not in messages
    assert "expected_outcomes" not in messages
    assert result.attempts[0].schema_document
    assert result.attempts[0].input_tokens == 91
    assert result.attempts[0].output_tokens == 17
    assert result.pack_sha256
    assert result.manual_assessment == "pending"


class CorrectingModel:
    def __init__(self) -> None:
        self.calls: int = 0

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        self.calls += 1
        if self.calls == 1:
            return StructuredResponse("{", "stop")
        return await NeedsInputModel().invoke(request, schema)


async def test_correction_retains_failed_content_and_both_actual_prompts() -> None:
    dataset: EvaluationDataset = load_dataset()
    result: RunResult = await evaluate_case(
        dataset.cases[4],
        EvaluationProfile(
            model="test-only", max_requests=2, network_retries=0, correction_retries=1
        ),
        CorrectingModel(),
        1,
    )
    assert result.error_code is None
    assert result.corrections == 1
    assert len(result.attempts) == 2
    assert result.attempts[0].content == "{"
    assert result.attempts[0].error_code == "json_invalid"
    assert result.attempts[1].error_code is None
    assert result.attempts[0].prompt_sha256 != result.attempts[1].prompt_sha256
    assert result.attempts[0].messages_json != result.attempts[1].messages_json
