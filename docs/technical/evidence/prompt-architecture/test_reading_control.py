"""Offline checks for evidence preservation and pre-HTTP failure accounting."""

import asyncio
from pathlib import Path
from typing import Final

import httpx
import pytest
from pydantic import BaseModel
from reading_control import PROFILE, Campaign

from backend.test_helpers.prompt_control_cases import reading_context
from solution_architect_ai.application.models.outbound.structured_models import StructuredRequest

pytestmark: Final = pytest.mark.anyio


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
