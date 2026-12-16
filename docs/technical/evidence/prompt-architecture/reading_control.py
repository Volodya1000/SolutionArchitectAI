"""One bounded campaign; all network sends and archived inputs are recorded separately."""

import asyncio
import gzip
import json
import os
import subprocess
from dataclasses import replace
from pathlib import Path
from time import monotonic
from typing import Final
from uuid import uuid4

import httpx
from pydantic import BaseModel, TypeAdapter

from backend.test_helpers.prompt_control_cases import operation_context, reading_context
from backend.test_helpers.prompt_evidence import narrow_answer
from backend.test_helpers.saved_conflict_case import (
    conflict_budget,
    conflict_generator,
    saved_conflict_context,
)
from solution_architect_ai.application.errors.clarification_errors import ClarificationConflict
from solution_architect_ai.application.errors.structured_errors import (
    StructuredErrorCode,
    StructuredGenerationFailure,
)
from solution_architect_ai.application.internal.agents.clarification_agent import ClarificationAgent
from solution_architect_ai.application.internal.context.clarifications.answer_validation import (
    check_resume,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.internal.models.clarification_review_models import (
    ClarificationReviewResult,
)
from solution_architect_ai.application.internal.models.execution_budget import ExecutionBudget
from solution_architect_ai.application.internal.prompts.extraction_pipeline import (
    current_extraction_pipeline_versions,
)
from solution_architect_ai.application.internal.prompts.structured_prompt import render_messages
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review import (
    ClarificationReview,
)
from solution_architect_ai.application.internal.workflows.clarifications.clarification_review_progress import (
    ClarificationReviewProgress,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
    ClarificationView,
    ResumeRun,
    SourceVersion,
)
from solution_architect_ai.application.models.inbound.model_profile import (
    ModelProfile,
    StructuredMode,
)
from solution_architect_ai.application.models.outbound.structured_models import (
    StructuredRequest,
    StructuredResponse,
)

ROOT: Final = Path(__file__).resolve().parent
OUTPUT: Final = ROOT / "reading-control.json.gz"
LIMIT: Final[int] = 8
PROFILE: Final = ModelProfile(
    "gemini-3.1-flash-lite", StructuredMode.JSON_TEXT, 1048576, 16384, 512, 32768, False
)


class Message(BaseModel):
    content: str


class Choice(BaseModel):
    message: Message
    finish_reason: str


class Usage(BaseModel):
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


class Completion(BaseModel):
    choices: list[Choice]
    usage: Usage
    model: str


class Campaign:
    def __init__(self, client: httpx.AsyncClient) -> None:
        if OUTPUT.exists():
            raise RuntimeError("Campaign already exists; do not restart automatically")
        self.client: httpx.AsyncClient = client
        self.sends: int = 0
        self.case: str = ""
        self.archived: list[int] = []
        self.events: list[dict[str, object]] = []
        self.sha: str = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        self.record(
            event="metadata",
            sha=self.sha,
            limit=LIMIT,
            versions=current_extraction_pipeline_versions().model_dump(),
            profile=PROFILE.__dict__,
            temperature=0.2,
        )

    def record(self, **event: object) -> None:
        self.events.append({"case": self.case, **event})
        OUTPUT.write_bytes(
            gzip.compress(
                json.dumps(
                    {"limit": LIMIT, "candidate": self.sha, "events": self.events},
                    ensure_ascii=False,
                    indent=2,
                    default=str,
                ).encode(),
                mtime=0,
            )
        )

    async def invoke[T: BaseModel](
        self, request: StructuredRequest, schema: type[T]
    ) -> StructuredResponse[T]:
        if self.archived:
            number: int = self.archived.pop(0)
            self.record(
                event="archive",
                series="narrow",
                id=number,
                schema=schema.__name__,
                text=narrow_answer(number),
            )
            return StructuredResponse(narrow_answer(number), "stop")
        if self.sends >= LIMIT:
            raise StructuredGenerationFailure(StructuredErrorCode.BUDGET_EXHAUSTED)
        self.sends += 1
        body: dict[str, object] = {
            "model": PROFILE.name,
            "messages": [
                {"role": m.role.value, "content": m.content}
                for m in render_messages(request, schema)
            ],
            "temperature": 0.2,
            "max_completion_tokens": PROFILE.output_limit,
        }
        self.record(event="send", id=self.sends, schema=schema.__name__, request=body)
        started: float = monotonic()
        try:
            response: httpx.Response = await self.client.post(
                os.environ["SAA_LLM__BASE_URL"].rstrip("/") + "/chat/completions",
                json=body,
                headers={"Authorization": "Bearer " + os.environ["SAA_LLM__API_KEY"]},
            )
            self.record(
                event="http_response",
                id=self.sends,
                status=response.status_code,
                seconds=monotonic() - started,
                body=response.text,
            )
            if response.is_error:
                code: StructuredErrorCode = (
                    StructuredErrorCode.RATE_LIMITED
                    if response.status_code == 429
                    else StructuredErrorCode.UNAVAILABLE
                    if response.status_code >= 500
                    else StructuredErrorCode.REJECTED
                )
                raise StructuredGenerationFailure(
                    code, retryable=response.status_code == 429 or response.status_code >= 500
                )
            completion: Completion = Completion.model_validate_json(response.content)
            choice: Choice = completion.choices[0]
            self.record(
                event="receive",
                id=self.sends,
                text=choice.message.content,
                finish=choice.finish_reason,
                usage=completion.usage.model_dump(),
                model=completion.model,
            )
            return StructuredResponse(
                choice.message.content,
                choice.finish_reason,
                input_tokens=completion.usage.prompt_tokens,
                output_tokens=completion.usage.completion_tokens,
            )
        except httpx.HTTPError as error:
            self.record(
                event="network_failure",
                id=self.sends,
                seconds=monotonic() - started,
                error=type(error).__name__,
            )
            raise StructuredGenerationFailure(
                StructuredErrorCode.CONNECTION, retryable=True
            ) from None

    async def run_case(
        self,
        name: str,
        context: ClarificationContext,
        *,
        archive: int | None = None,
        review_only: bool = False,
        questions: list[ClarificationQuestion] | None = None,
    ) -> None:
        self.case = name
        context = replace(context, profile=PROFILE)
        self.archived = [archive] if archive else []
        budget: ExecutionBudget = conflict_budget()
        budget.correction_retries = 2
        budget.network_retries = 1
        workflow: ClarificationReview = ClarificationReview(
            ClarificationAgent(conflict_generator(self))
        )
        try:
            if review_only:
                candidates: list[ClarificationQuestion] = (
                    questions
                    if questions is not None
                    else await workflow.clarification_agent.clarify(context, budget)
                )
                self.record(
                    event="candidates", questions=[q.model_dump(mode="json") for q in candidates]
                )
                progress: ClarificationReviewProgress = ClarificationReviewProgress(
                    context, 0, None
                )
                retained: list[ClarificationQuestion] = await workflow.review_decisions(
                    context, candidates, budget, progress
                )
                await progress.publish(budget, complete=True)
                result: ClarificationReviewResult = ClarificationReviewResult(
                    retained, progress.coverage, []
                )
            else:
                result = await workflow.run(context, budget)
            self.record(
                event="final",
                requests=budget.requests,
                corrections=budget.corrections,
                result={
                    "questions": [q.model_dump(mode="json") for q in result.questions],
                    "coverage": result.coverage.model_dump(mode="json"),
                    "assessments": [a.model_dump(mode="json") for a in result.assessments],
                },
            )
            view: ClarificationView = ClarificationView(
                run_id=uuid4(),
                history_id=uuid4(),
                questions=result.questions,
                conflict_assessments=result.assessments,
            )
            command: ResumeRun = ResumeRun(
                operation_id=uuid4(),
                question_revisions={q.id: q.revision for q in view.questions},
                source_versions=list(
                    {
                        (s.version_id, s.sha256): SourceVersion(
                            version_id=s.version_id, sha256=s.sha256
                        )
                        for q in view.questions
                        for s in q.sources
                    }.values()
                ),
            )
            try:
                check_resume(view, command)
                self.record(event="resume", allowed=True)
            except ClarificationConflict as error:
                self.record(event="resume", allowed=False, reason=str(error))
        except (StructuredGenerationFailure, ValueError, RuntimeError) as error:
            self.record(
                event="error",
                error=type(error).__name__,
                reason=str(error),
                requests=budget.requests,
                corrections=budget.corrections,
            )
        print(name, "HTTP sends cumulative:", self.sends, flush=True)  # noqa: T201


async def main() -> None:
    if os.environ["SAA_LLM__MODEL"] != PROFILE.name:
        raise RuntimeError("Model differs from the authorized profile")
    async with httpx.AsyncClient(timeout=600, follow_redirects=False) as client:
        campaign: Campaign = Campaign(client)
        await campaign.run_case("read-new", reading_context())
        await campaign.run_case(
            "read-old-candidate", reading_context(), archive=14, review_only=True
        )
        await campaign.run_case(
            "registration",
            operation_context("Архив регистрирует акт.", "Шлюз принимает сообщения для архива."),
            archive=16,
            review_only=True,
        )
        await campaign.run_case("read-business-gate", reading_context(business_gate=True))
        saved: dict[str, object] = TypeAdapter(dict[str, object]).validate_json(
            gzip.decompress((ROOT / "narrow.json.gz").read_bytes())
        )
        events: list[dict[str, object]] = TypeAdapter(list[dict[str, object]]).validate_python(
            saved["events"]
        )
        replay: dict[str, object] = next(
            e for e in events if e["event"] == "replay" and e["case"] == "P04"
        )
        result: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(replay["result"])
        questions: list[ClarificationQuestion] = TypeAdapter(
            list[ClarificationQuestion]
        ).validate_python(result["questions"])
        await campaign.run_case(
            "P04-linked-choice",
            saved_conflict_context(),
            review_only=True,
            questions=[
                q
                for q in questions
                if q.basis == "Склад получает номер заявки и инвентарный номер."
            ],
        )
        campaign.record(event="complete", sends=campaign.sends)


if __name__ == "__main__":
    asyncio.run(main())
