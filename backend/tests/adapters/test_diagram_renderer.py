import xml.etree.ElementTree as ET  # nosec B405: sanitized application SVG

import httpx
import pytest

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure
from solution_architect_ai.infrastructure.rendering.plantuml import PlantUMLRenderer
from solution_architect_ai.infrastructure.rendering.svg_sanitization import sanitize_svg


def test_svg_binds_parallel_edges_and_namesake_nodes_to_uuid_then_removes_links() -> None:
    svg: str = sanitize_svg(
        b'<svg xmlns="http://www.w3.org/2000/svg">'
        b'<g class="entity" id="ent1" data-qualified-name="n_00000000000000000000000000000001"><rect/><text>API 2</text></g>'
        b'<g class="entity" id="ent2" data-qualified-name="n_00000000000000000000000000000002"><rect/><text>API 2</text></g>'
        b'<g class="link" id="lnk3" data-entity-1="ent1" data-entity-2="ent2"><path/>'
        b'<a href="saa:edge:00000000000000000000000000000003"><text>E5: Data 2026</text></a>'
        b'<a href="saa:edge:00000000000000000000000000000003"><text>wrapped</text></a></g>'
        b'<g class="link" id="lnk4" data-entity-1="ent1" data-entity-2="ent2"><path/>'
        b'<a href="saa:edge:00000000000000000000000000000004"><text>E5: Data 2026</text></a></g>'
        b'<g data-entity-1="javascript:evil()" data-arbitrary="evil"/></svg>'
    )
    root: ET.Element = ET.fromstring(svg)  # nosec B314: sanitized application SVG
    assert [element.get("id") for element in root.iter() if "id" in element.attrib] == [
        "n_00000000000000000000000000000001",
        "n_00000000000000000000000000000002",
        "e_00000000000000000000000000000003",
        "e_00000000000000000000000000000004",
    ]
    assert [
        element.get("data-entity-1") for element in root.iter() if "data-entity-1" in element.attrib
    ] == ["n_00000000000000000000000000000001"] * 2
    assert [
        element.get("data-entity-2") for element in root.iter() if "data-entity-2" in element.attrib
    ] == ["n_00000000000000000000000000000002"] * 2
    assert "E5: Data 2026" in svg  # Numbers supplied by the subject are preserved.
    assert all(value not in svg for value in ("href", "saa:", "evil", "data-arbitrary", "<a "))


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


def test_svg_requires_utf8_and_rejects_deep_trees() -> None:
    alternate_encoding: bytes = '<!DOCTYPE svg [<!ENTITY demo "expanded">]><svg xmlns="http://www.w3.org/2000/svg"><text>&demo;</text></svg>'.encode(
        "utf-16"
    )
    deep: bytes = (
        b'<svg xmlns="http://www.w3.org/2000/svg">' + b"<g>" * 140 + b"</g>" * 140 + b"</svg>"
    )
    for data in (alternate_encoding, deep):
        with pytest.raises(ArchitectureFailure):
            sanitize_svg(data)


def test_svg_keeps_only_supported_paint_styles() -> None:
    svg: str = sanitize_svg(
        b'<svg xmlns="http://www.w3.org/2000/svg"><path style="stroke:#334155;stroke-width:1;position:fixed;fill:var(--paint);filter:blur(8px)"/></svg>'
    )
    assert "stroke:#334155" in svg
    assert "stroke-width:1" in svg
    assert all(value not in svg for value in ("position", "var(", "filter", "blur"))
