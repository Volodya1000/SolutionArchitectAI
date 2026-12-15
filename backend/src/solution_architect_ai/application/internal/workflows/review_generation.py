from time import monotonic

from pydantic import BaseModel

from solution_architect_ai.application.errors.review_errors import ReviewGenerationFailure
from solution_architect_ai.application.errors.structured_errors import StructuredGenerationFailure
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.extraction_policy import ExtractionPolicy
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredMessage,
    StructuredRequest,
)
from solution_architect_ai.application.protocols.outbound.capacity_protocols import CapacityGate
from solution_architect_ai.domain.messages import MessageRole


class ReviewGeneration:
    def __init__(
        self, generator: StructuredOutputGenerator, policy: ExtractionPolicy, capacity: CapacityGate
    ) -> None:
        self.generator: StructuredOutputGenerator = generator
        self.policy: ExtractionPolicy = policy
        self.capacity: CapacityGate = capacity

    @property
    def model_name(self) -> str:
        return self.policy.profile.name

    async def generate[T: BaseModel](self, instructions: str, payload: str, schema: type[T]) -> T:
        async with self.capacity.hold():
            try:
                return await self.generator.generate(
                    StructuredRequest(
                        (
                            StructuredMessage(MessageRole.SYSTEM, instructions),
                            StructuredMessage(MessageRole.USER, payload),
                        ),
                        self.policy.profile,
                    ),
                    schema,
                    ExecutionBudget(
                        max_total_requests=1,
                        deadline=monotonic() + self.policy.deadline,
                        request_timeout=self.policy.request_timeout,
                        network_retries=0,
                        correction_retries=0,
                    ),
                )
            except StructuredGenerationFailure as error:
                raise ReviewGenerationFailure(error.reason, error.context_size) from error
