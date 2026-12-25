"""Measure one synthetic HTTP request on the loopback interface, with no remote target."""

import argparse
import asyncio
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from time import monotonic_ns
from typing import Final, Literal
from uuid import uuid4

import httpx

from solution_architect_ai.application.models.inbound.timeout_measurement import (
    FailedRequest,
    HttpObservation,
    RequestMeasurement,
    TimeoutPlan,
)
from solution_architect_ai.domain.architecture.request_timeout import MAX_TIMEOUT_MS

LOOPBACK: Final[str] = "127.0.0.1"


async def serve_probe(
    delay_ms: int, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
) -> None:
    try:
        await reader.readuntil(b"\r\n\r\n")
        # A closed client ends a delayed probe immediately, even after a timeout.
        try:
            await asyncio.wait_for(reader.read(1), timeout=delay_ms / 1000)
        except TimeoutError:
            writer.write(b"HTTP/1.1 204 No Content\r\nConnection: close\r\n\r\n")
            await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()


async def measure_loopback(plan: TimeoutPlan, *, delay_ms: int) -> RequestMeasurement:
    if not 0 <= delay_ms <= MAX_TIMEOUT_MS:
        raise ValueError("Invalid simulated delay")
    server: asyncio.Server = await asyncio.start_server(partial(serve_probe, delay_ms), LOOPBACK, 0)
    limit: float = plan.limit_ms / 1000
    async with server, httpx.AsyncClient(trust_env=False, timeout=limit) as client:
        port: int = server.sockets[0].getsockname()[1]
        failure: Literal["timeout", "network_error"] | None = None
        measured_at: datetime = datetime.now(UTC)
        started: int = monotonic_ns()
        try:
            async with asyncio.timeout(limit):
                response: httpx.Response = await client.get(f"http://{LOOPBACK}:{port}/probe")
        except (TimeoutError, httpx.TimeoutException):
            failure = "timeout"
        except httpx.RequestError:
            failure = "network_error"
        elapsed_us: int = (monotonic_ns() - started + 999) // 1000
        result: HttpObservation | FailedRequest = (
            FailedRequest(kind=failure)
            if failure
            else HttpObservation(kind="response", status_code=response.status_code)
        )
    return RequestMeasurement(
        plan=plan,
        run_id=uuid4(),
        measured_at=measured_at,
        clock="monotonic",
        environment="loopback",
        method="GET",
        timeout_ms=plan.limit_ms,
        simulated_delay_ms=delay_ms,
        elapsed_us=elapsed_us,
        result=result,
    )


def main() -> None:
    parser: argparse.ArgumentParser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--delay-ms", type=int, default=250)
    parser.add_argument("--output", type=Path)
    args: argparse.Namespace = parser.parse_args()
    try:
        plan: TimeoutPlan = TimeoutPlan.model_validate_json(args.plan.read_bytes())
        sample: RequestMeasurement = asyncio.run(measure_loopback(plan, delay_ms=args.delay_ms))
    except (OSError, ValueError):
        parser.error("Check the plan file, local socket availability and delay in milliseconds.")
    output: Path = args.output or args.plan.with_name(f"timeout-{sample.run_id}.json")
    try:
        with output.open("x", encoding="utf-8") as stream:
            stream.write(sample.model_dump_json(indent=2) + "\n")
    except OSError:
        parser.error("Cannot create the result. Specify a new writable file with --output.")
    print(f"loopback {sample.result.kind} {sample.elapsed_us} us → {output}")


if __name__ == "__main__":
    main()
