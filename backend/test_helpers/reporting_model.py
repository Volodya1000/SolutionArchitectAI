import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Final

from pydantic import TypeAdapter

from solution_architect_ai.application.internal.models.clarification_agent_models import (
    ClarificationSet,
    QuestionCandidate,
)
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationPayload,
    ContextSource,
    RequirementContext,
)
from solution_architect_ai.application.models.dto import DTO
from solution_architect_ai.application.models.outbound.clarification_review_models import (
    SourceReviewVerdict,
)
from solution_architect_ai.application.models.outbound.evidence_models import Evidence
from solution_architect_ai.domain.requirements import RequirementCategory
from tools.fake_llm.server import (
    Handler,
    clarification_payload,
    document_fragments,
    question_review_fields,
    request_payloads,
)

FIXTURES: Final[Path] = Path(__file__).parents[1] / "tests/fixtures/pr4b"


class ReportingRequirement(DTO):
    category: RequirementCategory
    original_text: str
    normalized_text: str
    quote: str
    code: str | None = None


def reporting_extraction_answer(body: dict[str, object]) -> str:
    requirements: list[dict[str, object]] = []
    fixture: Path
    for fixture in (
        FIXTURES / "accepted-requirements.json",
        FIXTURES / "initial-facts.json",
    ):
        records: tuple[ReportingRequirement, ...] = TypeAdapter(
            tuple[ReportingRequirement, ...]
        ).validate_json(fixture.read_bytes())
        record: ReportingRequirement
        for record in records:
            source: dict[str, str] | None = next(
                (
                    fragment
                    for fragment in document_fragments(body)
                    if record.quote in fragment["text"]
                ),
                None,
            )
            if source is not None:
                requirements.append(
                    {
                        "category": record.category.value,
                        "original_text": record.original_text,
                        "normalized_text": record.normalized_text,
                        "evidence": [{"fragment_id": source["fragment_id"], "quote": record.quote}],
                    }
                )
    return json.dumps(
        {"requirements": requirements, "gaps": [], "contradictions": []}, ensure_ascii=False
    )


class ReportingHandler(Handler):
    def clarification_answer(self, _body: dict[str, object]) -> str:
        return ClarificationSet(questions=[]).model_dump_json()

    def structured(self, body: dict[str, object], _prompt: str) -> None:
        if clarification_payload(body) is not None:
            answer: str = self.clarification_answer(body)
        elif any(
            payload.get("role") == "clarification_review" for payload in request_payloads(body)
        ):
            verdict: SourceReviewVerdict = SourceReviewVerdict(
                resolved=False, reason="Условие не определено источником"
            )
            answer = json.dumps({**verdict.model_dump(), **question_review_fields(body)})
        else:
            answer = reporting_extraction_answer(body)
        payload: dict[str, object] = {
            "id": "reporting-fixture",
            "object": "chat.completion",
            "created": 1,
            "model": "fake-chat",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": answer},
                    "finish_reason": "stop",
                }
            ],
        }
        content: bytes = json.dumps(payload, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)


class ReportingQuestionHandler(ReportingHandler):
    def clarification_answer(self, body: dict[str, object]) -> str:
        payload: ClarificationPayload = ClarificationPayload.model_validate(
            clarification_payload(body)
        )
        if payload.decisions:
            return ClarificationSet(questions=[]).model_dump_json()
        requirement: RequirementContext | None = next(
            (
                item
                for item in payload.requirements
                if item.original_text.startswith("Получать новые продажи")
            ),
            None,
        )
        fragment: ContextSource | None = next(
            (item for item in payload.fragments if item.text.startswith("| R-01 |")), None
        )
        if requirement is None or fragment is None:
            return ClarificationSet(questions=[]).model_dump_json()
        return ClarificationSet(
            questions=[
                QuestionCandidate(
                    gap_key="fixture:acceptance-window",
                    text="Как подтвердить интервал проверки?",
                    basis="Интервал проверки требует решения владельца",
                    dependent_decision="Интервал проверки",
                    blocking=True,
                    requirement_ids=[requirement.id],
                    evidence=[Evidence(fragment_id=fragment.fragment_id, quote=fragment.text)],
                )
            ]
        ).model_dump_json()


@asynccontextmanager
async def reporting_model_server(*, with_question: bool = False) -> AsyncGenerator[str]:
    handler: type[ReportingHandler] = (
        ReportingQuestionHandler if with_question else ReportingHandler
    )
    server: ThreadingHTTPServer = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread: Thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        await asyncio.to_thread(server.shutdown)
        await asyncio.to_thread(thread.join)
        server.server_close()
