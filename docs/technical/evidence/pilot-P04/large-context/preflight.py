"""Offline replay of full requests, including schema and two correction reservations."""

import asyncio
import json
import os
import sys
from pathlib import Path

from pydantic import TypeAdapter
from solution_architect_ai.application.internal.agents.clarification_agent import (
    ClarificationAgent,
)
from solution_architect_ai.application.internal.agents.conflict_assessment_agent import (
    ConflictAssessmentAgent,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_builder import (
    ClarificationContextBuilder,
)
from solution_architect_ai.application.internal.context.clarifications.clarification_context_planner import (
    ClarificationContextPlanner,
)
from solution_architect_ai.application.internal.policies.generation_policy import (
    GenerationPolicy,
)
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import (
    render_messages,
    token_messages,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.structured_output_generator import (
    StructuredOutputGenerator,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    DecisionResult,
)
from solution_architect_ai.application.models.inbound.extraction_models import (
    RequirementView,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
)
from solution_architect_ai.di.main import bootstrap
from solution_architect_ai.di.model_profiles import generation_profile
from solution_architect_ai.di.providers.extraction import ExtractionProvider
from solution_architect_ai.domain.documents import ParsedDocument
from solution_architect_ai.infrastructure.concurrency.execution import (
    AsyncioTechnicalExecution,
)
from solution_architect_ai.infrastructure.llm.response_decoder import (
    PydanticResponseDecoder,
)
from solution_architect_ai.infrastructure.resilience.retry import TenacityRetryExecutor

previous = Path(__file__).resolve().parents[1] / "continuation-2026-12-13"
sys.path.insert(0, str(previous))
from stand import configure_gemini


class Offline:
    async def invoke(self, *_args):
        raise AssertionError("No network calls in preflight")


async def main():
    configure_gemini()
    os.environ["SAA_MODE"] = "production"
    os.environ["SAA_DATABASE__CREDENTIALS__PASSWORD"] = "unused-offline"
    settings = bootstrap()
    builder = ExtractionProvider().extraction_context_builder(settings)
    profile = generation_profile(settings.llm)
    generator = StructuredOutputGenerator(
        Offline(),
        GenerationPolicy(1, 1800, 2, 128, 60, profile.input_budget),
        builder.token_counter,
        TenacityRetryExecutor(),
        AsyncioTechnicalExecution(),
        PydanticResponseDecoder(),
    )
    review = ClarificationReview(
        ClarificationAgent(generator)
    ).clarification_evidence_agent
    result = {
        "calls": 0,
        "budget": profile.input_budget,
        "output_limit": profile.output_limit,
        "service_tokens": profile.service_tokens,
        "stages": [],
    }
    for case in ("A", "B", "C", "C-history"):
        name = (
            "compact-primary-A-a00f45a"
            if case == "A"
            else f"owned-repeat-{case[0]}-99b91a5"
        )
        data = json.loads((previous / "results" / f"{name}.json").read_text())
        doc = TypeAdapter(ParsedDocument).validate_python(data["parsed"])
        requirements = TypeAdapter(list[RequirementView]).validate_python(
            data["run"]["requirements"]
        )
        saved = (
            json.loads((previous / "results/owned-C-answer-conflict.json").read_text())[
                "after_resume"
            ]
            if case == "C-history"
            else {}
        )
        questions = TypeAdapter(list[ClarificationQuestion]).validate_python(
            saved.get("questions", [])
        )
        answers = TypeAdapter(list[DecisionResult]).validate_python(
            saved.get("decisions", [])
        )
        cb = ClarificationContextBuilder()
        fragments = cb.build((doc,), [], [], [], profile).part.fragments
        context = cb.build_fragments(
            fragments,
            requirements,
            questions,
            answers,
            profile,
            pipeline_versions=current_extraction_pipeline_versions(),
        )
        pack = builder.build((doc,), "")
        reason = builder.split_reason(fragments, "")
        result["stages"].append(
            dict(
                case=case,
                stage="extraction",
                input=builder.estimate(fragments, ""),
                output=builder.response_estimate(fragments),
                parts=len(pack.parts),
                split_reason=reason,
            )
        )
        assert len(pack.parts) == 1 and reason is None
        subject = (
            questions[0]
            if questions
            else ClarificationQuestion(
                id=requirements[0].id,
                gap_key="measurement",
                text="Какое из условий применяется?",
                basis="Оценка размера",
                dependent_decision="Выбор",
                blocking=True,
                requirement_ids=[requirements[0].id],
                sources=requirements[0].sources,
            )
        )
        for schema, build, expected in (
            (
                ClarificationAgent.schema(context),
                lambda ctx: StructuredRequest(ctx.part.messages, ctx.profile),
                2048,
            ),
            (review.schema(context), lambda ctx: review.request(subject, ctx), 1024),
            (
                ConflictAssessmentAgent.schema(context),
                lambda ctx: ConflictAssessmentAgent.request(requirements[0], ctx),
                512,
            ),
        ):
            request = build(context)
            count = builder.token_counter.count(
                token_messages(render_messages(request, schema, reserve_corrections=2))
            )
            windows = await ClarificationContextPlanner(
                generator, 2, response_schema=schema, request_builder=build
            ).plan(context)
            result["stages"].append(
                dict(
                    case=case,
                    stage=schema.__name__,
                    input=count,
                    output=expected,
                    decisions=len(
                        json.loads(request.messages[1].content).get("decisions", [])
                    ),
                    parts=len(windows),
                    split_reason="input"
                    if count > profile.input_budget
                    else "planner"
                    if len(windows) > 1
                    else None,
                )
            )
            assert len(windows) == 1 and count <= profile.input_budget
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
