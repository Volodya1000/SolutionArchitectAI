import asyncio
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from typing import Final

import pytest
from pydantic import TypeAdapter

from backend.test_helpers.legacy_extraction_contract import pin_quote_contract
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
from tools.fake_llm.design import design_answer
from tools.fake_llm.server import (
    Handler,
    clarification_payload,
    document_fragments,
    question_review_answer,
    request_payloads,
    schema_property_requested,
)

FIXTURES: Final[Path] = Path(__file__).parents[1] / "tests/fixtures/pr4b"


class ReportingRequirement(DTO):
    category: RequirementCategory
    original_text: str
    normalized_text: str
    quote: str
    code: str | None = None


class AdministrativeFragment(DTO):
    quote: str
    kind: str
    reason: str


def reporting_inventory(body: dict[str, object]) -> dict[str, object]:
    if not schema_property_requested(body, "non_requirement_fragments"):
        return {}
    records: tuple[AdministrativeFragment, ...] = TypeAdapter(
        tuple[AdministrativeFragment, ...]
    ).validate_json((FIXTURES / "administrative-fragments.json").read_bytes())
    return {
        "non_requirement_fragments": [
            {"fragment_id": fragment["fragment_id"], "kind": record.kind, "reason": record.reason}
            for fragment in document_fragments(body)
            for record in records
            if fragment["text"] == record.quote
        ]
    }


def reporting_extraction_answer(body: dict[str, object]) -> str:
    requirements: list[dict[str, object]] = []
    fixture: Path
    for fixture in (
        FIXTURES / "accepted-requirements.json",
        FIXTURES / "initial-facts.json",
        FIXTURES / "context-facts.json",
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
        {
            "requirements": requirements,
            "gaps": [],
            "contradictions": [],
            **reporting_inventory(body),
        },
        ensure_ascii=False,
    )


class ReportingHandler(Handler):
    def clarification_answer(self, _body: dict[str, object]) -> str:
        return ClarificationSet(questions=[]).model_dump_json()

    def structured(self, body: dict[str, object], _prompt: str) -> None:
        initial: str | None = design_answer(body)
        if initial is not None:
            answer: str = initial
        elif clarification_payload(body) is not None:
            answer = self.clarification_answer(body)
        elif any(
            payload.get("role") == "clarification_review" for payload in request_payloads(body)
        ):
            verdict: SourceReviewVerdict = SourceReviewVerdict(
                resolved=False, reason="Условие не определено источником"
            )
            answer = question_review_answer(body, verdict.model_dump())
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
                if (item.original_text or item.normalized_text).startswith("Получать новые продажи")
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
        # These frozen oracle records contain model-authored normalized text. Keep
        # their original contract; current source selection has separate coverage.
        with pytest.MonkeyPatch.context() as contract_patch:
            pin_quote_contract(contract_patch)
            yield f"http://127.0.0.1:{server.server_port}/v1"
    finally:
        await asyncio.to_thread(server.shutdown)
        await asyncio.to_thread(thread.join)
        server.server_close()
