import json
from pathlib import Path
from time import monotonic
from typing import Final

from pydantic import BaseModel, TypeAdapter

from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.review_source_bindings import (
    review_source_bindings,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.policies.generation_policy import GenerationPolicy
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.validation.evidence import verify_evidence
from solution_architect_ai.application.internal.validation.source_selection import (
    bind_source_selection,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
    SourceRef,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)
from solution_architect_ai.application.protocols.outbound.structured_protocols import (
    StructuredModel,
)
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.domain.requirements import RequirementCategory
from solution_architect_ai.infrastructure.concurrency.execution import AsyncioTechnicalExecution
from solution_architect_ai.infrastructure.context import LangChainTokenCounter
from solution_architect_ai.infrastructure.llm.response_decoder import PydanticResponseDecoder
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

SAVED_CONFLICT: Final[Path] = (
    Path(__file__).parents[2]
    / "docs/technical/evidence/pilot-P04/continuation-2026-12-13/results/prefix-primary-C-d816705.json"
)


def saved_conflict_context() -> ClarificationContext:
    raw: dict[str, object] = json.loads(SAVED_CONFLICT.read_text())
    run: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(raw["run"])
    requirements: list[RequirementView] = TypeAdapter(list[RequirementView]).validate_python(
        run["requirements"]
    )
    document: ParsedDocument = TypeAdapter(ParsedDocument).validate_python(raw["parsed"])
    builder: ClarificationContextBuilder = ClarificationContextBuilder()
    profile: ModelProfile = ModelProfile("test", StructuredMode.JSON_TEXT, 12288, 6912, 256)
    return builder.build_fragments(
        builder.build((document,), requirements, [], [], profile).part.fragments,
        requirements,
        [],
        [],
        profile,
        pipeline_versions=current_extraction_pipeline_versions(),
    )


def saved_candidate(context: ClarificationContext, aliases: list[str]) -> RequirementView:
    evidence: list[Evidence] = bind_source_selection(
        aliases, context.part, bindings=review_source_bindings(context)
    )
    sources: list[SourceRef] = [verify_evidence(item, context.part) for item in evidence]
    return RequirementView(
        id=context.requirements[0].id,
        category=RequirementCategory.CONTRADICTION,
        original_text="\n".join(source.quote for source in sources),
        normalized_text="\n".join(source.quote for source in sources),
        sources=sources,
    )


class SavedConflictResponse:
    def __init__(self, ordinal: int) -> None:
        raw: dict[str, object] = json.loads(SAVED_CONFLICT.read_text())
        traces: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
            raw["trace"]
        )
        self.response: str = TypeAdapter(str).validate_python(traces[ordinal]["response"])

    async def invoke[T: BaseModel](
        self, _request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        if "evidence_fragment_ids" not in schema.model_fields:
            return StructuredResponse(self.response, "stop")
        payload: dict[str, object] = json.loads(self.response)
        evidence: list[dict[str, str]] = TypeAdapter(list[dict[str, str]]).validate_python(
            payload.pop("evidence")
        )
        payload["evidence_fragment_ids"] = [item["fragment_id"] for item in evidence]
        return StructuredResponse(json.dumps(payload, ensure_ascii=False), "stop")


def conflict_generator(model: StructuredModel) -> StructuredOutputGenerator:
    return StructuredOutputGenerator(
        model,
        GenerationPolicy(1, 1800, 0, 128, 0, 5120),
        LangChainTokenCounter(2, chat_prompt=False),
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )


def conflict_budget() -> ExecutionBudget:
    return ExecutionBudget(128, monotonic() + 1800, 600, correction_retries=0)
