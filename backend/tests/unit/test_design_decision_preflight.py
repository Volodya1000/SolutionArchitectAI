from time import monotonic

import pytest
from pydantic import BaseModel

from solution_architect_ai.application.internal.agents.architecture_design_agent import (
    ArchitectureDesignAgent,
)
from solution_architect_ai.application.internal.models.design_agent_models import (
    DesignCitation,
    DesignNeedsInput,
    DesignResponse,
)
from solution_architect_ai.application.internal.models.design_context_models import (
    DesignAlias,
    DesignContext,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.domain.architecture.common import SubjectKind
from tools.design_evaluation.dataset import load_dataset
from tools.design_evaluation.run_models import EvaluationProfile
from tools.design_evaluation.runner import case_context, generator_for, model_profile


class NoModelCalls:
    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, _schema: type[T]
    ) -> StructuredResponse[T]:
        raise AssertionError("An accepted assignment needs a review question before any model call")


@pytest.mark.anyio
async def test_accepted_decision_is_explicitly_cited_without_a_model_call_or_write() -> None:
    context: DesignContext = case_context(load_dataset().cases[8])
    profile: EvaluationProfile = EvaluationProfile(model="synthetic")
    budget: ExecutionBudget = ExecutionBudget(3, monotonic() + 5, 2)
    response: DesignResponse = await ArchitectureDesignAgent(
        generator_for(NoModelCalls(), profile)
    ).design(context, model_profile(profile), budget)
    assert isinstance(response.result, DesignNeedsInput)
    assert budget.requests == 0
    evidence: DesignCitation = response.result.available_evidence[0]
    binding: DesignAlias = next(item for item in context.aliases if item.alias == evidence.ref)
    assert binding.ref.kind == SubjectKind.DECISION
    assert binding.ref.revision == 6
    assert str(binding.ref.id) in response.result.question
    assert evidence.quote in binding.text
    assert context.model.decisions[0].revision == 6
