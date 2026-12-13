"""Measurement-only sitecustomize observing the unmodified configured provider."""

import json
import os
import threading
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Any, Final

import httpx

TRACE: Final[Path] = Path(os.environ.get("P01_HTTP_TRACE", "/p01-trace"))
HOST: Final[str] = "generativelanguage.googleapis.com"
LOCK: Final[threading.Lock] = threading.Lock()
ORIGINAL_SYNC: Final = httpx.Client.send
ORIGINAL_ASYNC: Final = httpx.AsyncClient.send


def append(event: dict[str, object]) -> None:
    with (TRACE / "http.jsonl").open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")


def begin(request: httpx.Request) -> int:
    with LOCK:
        counter: Path = TRACE / "count.txt"
        number: int = int(counter.read_text()) + 1 if counter.exists() else 1
        if number > int(os.environ.get("P01_HTTP_LIMIT", "200")):
            raise RuntimeError("P01 operational HTTP guard exhausted")
        counter.write_text(str(number), encoding="utf-8")
        append(
            {
                "event": "start",
                "number": number,
                "at": datetime.now(UTC).isoformat(),
                "method": request.method,
                "path": request.url.path,
            }
        )
        if request.method == "POST":
            # Synthetic bodies only; exclude headers, credentials and query strings.
            (TRACE / f"request-{number}.json").write_bytes(request.content)
        return number


def finish(
    number: int,
    started: float,
    response: httpx.Response | None,
    error: str | None = None,
) -> None:
    event: dict[str, object] = {
        "event": "finish",
        "number": number,
        "at": datetime.now(UTC).isoformat(),
        "seconds": round(perf_counter() - started, 3),
    }
    if response is not None:
        event["status"] = response.status_code
        if response.is_success and response.is_stream_consumed:
            try:
                body: dict[str, object] = response.json()
                event["usage"] = body.get("usage")
                (TRACE / f"response-{number}.json").write_bytes(response.content)
            except (ValueError, httpx.ResponseNotRead):
                event["usage"] = "unavailable"
    if error is not None:
        event["error_type"] = error
    with LOCK:
        append(event)


def sync_send(
    client: httpx.Client, request: httpx.Request, **kwargs: Any
) -> httpx.Response:
    if request.url.host != HOST:
        return ORIGINAL_SYNC(client, request, **kwargs)
    number: int = begin(request)
    started: float = perf_counter()
    try:
        response: httpx.Response = ORIGINAL_SYNC(client, request, **kwargs)
    except Exception as error:
        finish(number, started, None, type(error).__name__)
        raise
    finish(number, started, response)
    return response


async def async_send(
    client: httpx.AsyncClient, request: httpx.Request, **kwargs: Any
) -> httpx.Response:
    if request.url.host != HOST:
        return await ORIGINAL_ASYNC(client, request, **kwargs)
    number: int = begin(request)
    started: float = perf_counter()
    try:
        response: httpx.Response = await ORIGINAL_ASYNC(client, request, **kwargs)
    except Exception as error:
        finish(number, started, None, type(error).__name__)
        raise
    finish(number, started, response)
    return response


if os.environ.get("P01_OBSERVE_HTTP") == "1":
    httpx.Client.send = sync_send
    httpx.AsyncClient.send = async_send
