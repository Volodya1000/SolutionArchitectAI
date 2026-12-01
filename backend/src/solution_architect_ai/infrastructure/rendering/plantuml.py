"""Bounded PlantUML HTTP transport; its APP-scoped client is owned by DI."""

import asyncio

import httpx

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure


class PlantUMLRenderer:
    def __init__(self, http_client: httpx.AsyncClient, base_url: str) -> None:
        self.http_client: httpx.AsyncClient = http_client
        self.base_url: str = base_url.rstrip("/")
        self.render_capacity: asyncio.Semaphore = asyncio.Semaphore(2)

    async def render(self, puml: str) -> bytes:
        try:
            async with (
                asyncio.timeout(15),
                self.render_capacity,
                self.http_client.stream(
                    "POST",
                    self.base_url + "/svg",
                    content=puml.encode(),
                    headers={
                        "Content-Type": "text/plain; charset=utf-8",
                        "Accept-Encoding": "identity",
                    },
                    timeout=10,
                    follow_redirects=False,
                ) as response,
            ):
                response.raise_for_status()
                if response.headers.get("content-encoding", "identity") not in {"", "identity"}:
                    raise ArchitectureFailure(
                        "diagram_renderer_invalid",
                        "PlantUML вернул неподдерживаемое сжатие SVG",
                        status_code=503,
                    )
                data: bytearray = bytearray()
                chunk: bytes
                async for chunk in response.aiter_bytes(chunk_size=65536):
                    data.extend(chunk)
                    if len(data) > 2_000_000:
                        raise ArchitectureFailure(
                            "diagram_renderer_too_large",
                            "SVG превышает лимит 2 МБ",
                            status_code=503,
                        )
            return bytes(data)
        except (httpx.HTTPError, TimeoutError):
            raise ArchitectureFailure(
                "diagram_renderer_unavailable",
                "PlantUML недоступен или превысил время ожидания",
                status_code=503,
            ) from None
