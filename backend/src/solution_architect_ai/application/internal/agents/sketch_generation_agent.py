from functools import partial
from time import monotonic

from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.context.sketch_context import sketch_sources
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.models.sketch_agent_models import (
    ColdStartSketchResponse,
    SketchResponse,
)
from solution_architect_ai.application.internal.policies.sketch_policy import SketchGenerationPolicy
from solution_architect_ai.application.internal.prompts.sketch_prompt import sketch_messages
from solution_architect_ai.application.internal.validation.sketch_validation import validated_sketch
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.model_profile import ModelProfile
from solution_architect_ai.application.models.inbound.sketch_graph_models import (
    SketchGraph,
    SketchKind,
    SketchSource,
)
from solution_architect_ai.application.models.outbound.sketch_models import SketchGenerationContext
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest


class SketchGenerationAgent:
    def __init__(
        self,
        structured_output_generator: StructuredOutputGenerator,
        model_profile: ModelProfile,
        sketch_policy: SketchGenerationPolicy,
    ) -> None:
        self.structured_output_generator: StructuredOutputGenerator = structured_output_generator
        self.model_profile: ModelProfile = model_profile
        self.sketch_policy: SketchGenerationPolicy = sketch_policy

    async def generate_sketch(
        self,
        context: SketchGenerationContext,
        kind: SketchKind,
        instruction: str,
        previous_graph: SketchGraph | None = None,
    ) -> SketchGraph:
        if not instruction.strip() or len(instruction) > 8000:
            raise StructuredGenerationFailure(StructuredErrorCode.REJECTED)
        if previous_graph is not None and previous_graph.kind != kind:
            raise StructuredGenerationFailure(StructuredErrorCode.REJECTED)
        sources: tuple[SketchSource, ...] = sketch_sources(context)
        budget: ExecutionBudget = ExecutionBudget(
            max_total_requests=self.sketch_policy.requests,
            deadline=monotonic() + self.sketch_policy.deadline,
            request_timeout=self.sketch_policy.request_timeout,
            network_retries=self.sketch_policy.network_retries,
            correction_retries=self.sketch_policy.validation_retries,
        )
        schema: type[SketchResponse] = (
            SketchResponse if context.model.objects else ColdStartSketchResponse
        )
        response: SketchResponse = await self.structured_output_generator.generate(
            StructuredRequest(
                sketch_messages(context, kind, instruction, sources, previous_graph),
                self.model_profile,
                correction_guidance=(
                    "Use a short exact quote from a single cited fragment. If evidence spans fragments, "
                    "cite each separately. Correct invalid directions, preserve correct fields, and return the complete graph."
                ),
                retain_last_response=True,
            ),
            schema,
            budget,
            validator=partial(
                self._validate_response,
                context=context,
                kind=kind,
                sources=sources,
                previous_graph=previous_graph,
            ),
        )
        return validated_sketch(response, context, kind, sources, previous_graph)

    @staticmethod
    def _validate_response(
        response: SketchResponse,
        *,
        context: SketchGenerationContext,
        kind: SketchKind,
        sources: tuple[SketchSource, ...],
        previous_graph: SketchGraph | None,
    ) -> None:
        validated_sketch(response, context, kind, sources, previous_graph)
