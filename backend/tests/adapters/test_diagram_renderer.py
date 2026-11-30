import httpx
import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer, sanitize_svg


def test_svg_removes_active_content_links_and_external_resources() -> None:
    svg: str = sanitize_svg(
        """<svg xmlns="http://www.w3.org/2000/svg" onload="evil()">
    <script>evil()</script><foreignObject/><image href="https://evil"/>
    <a href="javascript:evil()"><text>Русский текст</text></a>
    <path d="M0 0 L1 1" style="stroke:#000;fill:url(https://evil)"/>
    </svg>""".encode()
    )
    assert "Русский текст" in svg
    assert all(
        value not in svg
        for value in ("onload", "script", "foreignObject", "https://", "href", "url(")
    )


@pytest.mark.anyio
async def test_renderer_handles_failure_and_rejects_oversize_response() -> None:
    def reject(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    async with httpx.AsyncClient(transport=httpx.MockTransport(reject)) as client:
        with pytest.raises(ArchitectureFailure, match="PlantUML"):
            await PlantUMLRenderer(client, "http://plantuml:8080").render("@startuml\n@enduml\n")

    def oversized(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"x" * 2_000_001)

    async with httpx.AsyncClient(transport=httpx.MockTransport(oversized)) as client:
        with pytest.raises(ArchitectureFailure, match="лимит"):
            await PlantUMLRenderer(client, "http://plantuml:8080").render("@startuml\n@enduml\n")


def test_svg_rejects_doctype_and_non_svg() -> None:
    for data in (
        b'<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg/>',
        b"<html/>",
        b"bad",
    ):
        with pytest.raises(ArchitectureFailure):
            sanitize_svg(data)
