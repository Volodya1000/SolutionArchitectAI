"""Offline checks for evidence preservation and pre-HTTP failure accounting."""

import asyncio
import gzip
from pathlib import Path
from typing import Final

import httpx
import pytest
from pydantic import BaseModel, TypeAdapter
from reading_control import PROFILE, ROOT, Campaign

from backend.test_helpers.prompt_control_cases import operation_context, reading_context
from backend.test_helpers.saved_conflict_case import saved_conflict_context
from solution_architect_ai.application.internal.models.clarification_context_models import (
    ClarificationContext,
)
from solution_architect_ai.application.models.inbound.clarification_models import (
    ClarificationQuestion,
)
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest

pytestmark: Final = pytest.mark.anyio


@pytest.fixture(autouse=True)
def offline_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(
        "SAA_LLM__BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
    )
    monkeypatch.setenv("SAA_LLM__API_KEY", "offline-test-only")


async def test_campaign_cannot_overwrite_an_existing_log(tmp_path: Path) -> None:
    output: Path = tmp_path / "previous.json.gz"
    await asyncio.to_thread(output.write_bytes, b"historical failure")
    async with httpx.AsyncClient() as client:
        with pytest.raises(FileExistsError):
            Campaign(client, "next", output)
    assert await asyncio.to_thread(output.read_bytes) == b"historical failure"


async def test_connection_failure_records_attempts_without_http_sends(tmp_path: Path) -> None:
    def unavailable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("offline", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(unavailable)) as client:
        campaign: Campaign = Campaign(client, "connection-failure", tmp_path / "failure.gz")
        await campaign.run_case("read-new", reading_context())
    assert campaign.attempts == 2  # Production allows one network retry.
    assert campaign.sends == 0
    assert [e["event"] for e in campaign.events].count("network_failure") == 2
    assert campaign.events[-1]["event"] == "error"


async def test_archived_response_consumes_no_http_attempt(tmp_path: Path) -> None:
    async with httpx.AsyncClient() as client:
        campaign: Campaign = Campaign(client, "archive", tmp_path / "archive.gz")
        campaign.archived = [14]
        response = await campaign.invoke(StructuredRequest((), PROFILE), BaseModel)
    assert response.text
    assert campaign.attempts == campaign.sends == 0
    assert campaign.events[-1]["event"] == "archive"


def evidence(series: str, case: str) -> list[dict[str, object]]:
    raw: dict[str, object] = TypeAdapter(dict[str, object]).validate_json(
        gzip.decompress((ROOT / f"{series}.json.gz").read_bytes())
    )
    return [
        e
        for e in TypeAdapter(list[dict[str, object]]).validate_python(raw["events"])
        if e["case"] == case
    ]


def question_projection(final: dict[str, object]) -> list[dict[str, object]]:
    result: dict[str, object] = TypeAdapter(dict[str, object]).validate_python(final["result"])
    questions: list[ClarificationQuestion] = TypeAdapter(
        list[ClarificationQuestion]
    ).validate_python(result["questions"])
    return [
        {
            "text": q.text,
            "basis": q.basis,
            "dependent_decision": q.dependent_decision,
            "blocks_completion": q.blocks_completion,
            "sources": [s.model_dump(mode="json") for s in q.sources],
        }
        for q in questions
    ]


@pytest.mark.parametrize("series", ["reading-27-initial", "reading-27-confirm"])
@pytest.mark.parametrize(
    "case",
    ["read-new", "read-old-candidate", "registration", "read-business-gate", "P04-linked-choice"],
)
async def test_live_evidence_replays_with_identical_messages_and_final_business_state(
    series: str, case: str, tmp_path: Path
) -> None:
    events: list[dict[str, object]] = evidence(series, case)
    attempts: list[dict[str, object]] = [e for e in events if e["event"] == "attempt"]
    responses: list[dict[str, object]] = [e for e in events if e["event"] == "http_response"]
    observed: list[dict[str, object]] = []

    def replay(request: httpx.Request) -> httpx.Response:
        body: dict[str, object] = TypeAdapter(dict[str, object]).validate_json(request.content)
        assert body == attempts[len(observed)]["request"]
        response: dict[str, object] = responses[len(observed)]
        observed.append(body)
        return httpx.Response(200, text=str(response["body"]))

    context: ClarificationContext = (
        operation_context("Архив регистрирует акт.", "Шлюз принимает сообщения для архива.")
        if case == "registration"
        else saved_conflict_context()
        if case == "P04-linked-choice"
        else reading_context(business_gate=case == "read-business-gate")
    )
    questions: list[ClarificationQuestion] | None = (
        TypeAdapter(list[ClarificationQuestion]).validate_python(
            next(e["questions"] for e in events if e["event"] == "candidates")
        )
        if case == "P04-linked-choice"
        else None
    )
    async with httpx.AsyncClient(transport=httpx.MockTransport(replay)) as client:
        campaign: Campaign = Campaign(client, "offline-replay", tmp_path / "replay.gz")
        await campaign.run_case(
            case,
            context,
            archive=14 if case == "read-old-candidate" else 16 if case == "registration" else None,
            review_only=case in {"read-old-candidate", "registration", "P04-linked-choice"},
            questions=questions,
        )
    assert len(observed) == len(attempts) == len(responses)
    assert campaign.sends == 0
    expected: dict[str, object] = next(e for e in events if e["event"] == "final")
    actual: dict[str, object] = next(e for e in campaign.events if e["event"] == "final")
    assert question_projection(actual) == question_projection(expected)
    assert next(e for e in campaign.events if e["event"] == "resume") == next(
        e for e in events if e["event"] == "resume"
    )
