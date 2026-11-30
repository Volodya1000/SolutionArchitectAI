import asyncio
import xml.etree.ElementTree as ET  # nosec B405: DTD/entity declarations rejected before parsing
from typing import Final

import httpx

from solution_architect_ai.application.errors.architecture_errors import ArchitectureFailure

_ELEMENTS: Final[frozenset[str]] = frozenset(
    {
        "svg",
        "g",
        "defs",
        "clipPath",
        "rect",
        "path",
        "polygon",
        "polyline",
        "line",
        "ellipse",
        "circle",
        "text",
        "tspan",
        "title",
        "desc",
    }
)
_ATTRIBUTES: Final[frozenset[str]] = frozenset(
    {
        "id",
        "class",
        "width",
        "height",
        "viewBox",
        "preserveAspectRatio",
        "version",
        "x",
        "y",
        "x1",
        "x2",
        "y1",
        "y2",
        "cx",
        "cy",
        "rx",
        "ry",
        "r",
        "d",
        "points",
        "fill",
        "stroke",
        "stroke-width",
        "stroke-dasharray",
        "stroke-linecap",
        "stroke-linejoin",
        "transform",
        "font-family",
        "font-size",
        "font-weight",
        "font-style",
        "textLength",
        "lengthAdjust",
        "text-anchor",
        "dominant-baseline",
        "opacity",
        "style",
    }
)


def sanitize_svg(data: bytes) -> str:
    if b"<!" in data.upper().replace(b"<!--", b""):
        # PlantUML emits comments; declarations and entity expansion are forbidden.
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "PlantUML вернул небезопасный SVG", status_code=503
        )
    try:
        root: ET.Element = ET.fromstring(data)  # nosec B314: declarations rejected above
    except ET.ParseError:
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "PlantUML вернул некорректный SVG", status_code=503
        ) from None
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ArchitectureFailure(
            "diagram_renderer_invalid", "PlantUML не вернул SVG", status_code=503
        )
    _sanitize_element(root)
    return ET.tostring(root, encoding="unicode")


def _sanitize_element(element: ET.Element) -> None:
    child: ET.Element
    for child in list(element):
        local: str = child.tag.rsplit("}", 1)[-1]
        if local == "a":
            _sanitize_element(child)
            index: int = list(element).index(child)
            element.remove(child)
            for descendant in reversed(list(child)):
                element.insert(index, descendant)
        elif local not in _ELEMENTS or not child.tag.startswith("{http://www.w3.org/2000/svg}"):
            element.remove(child)
        else:
            _sanitize_element(child)
    key: str
    value: str
    for key, value in list(element.attrib.items()):
        if key not in _ATTRIBUTES or any(
            c in value.lower() for c in ("url(", "javascript:", "@import", "expression", "\\")
        ):
            del element.attrib[key]


class PlantUMLRenderer:
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self.client: httpx.AsyncClient = client
        self.base_url: str = base_url.rstrip("/")
        self.capacity: asyncio.Semaphore = asyncio.Semaphore(2)

    async def render(self, puml: str) -> str:
        try:
            async with (
                asyncio.timeout(15),
                self.capacity,
                self.client.stream(
                    "POST",
                    self.base_url + "/svg",
                    content=puml.encode(),
                    headers={"Content-Type": "text/plain; charset=utf-8"},
                    timeout=10,
                    follow_redirects=False,
                ) as response,
            ):
                response.raise_for_status()
                data: bytearray = bytearray()
                chunk: bytes
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 2_000_000:
                        raise ArchitectureFailure(
                            "diagram_renderer_too_large",
                            "SVG превышает лимит 2 МБ",
                            status_code=503,
                        )
            return sanitize_svg(bytes(data))
        except (httpx.HTTPError, TimeoutError):
            raise ArchitectureFailure(
                "diagram_renderer_unavailable",
                "PlantUML недоступен или превысил время ожидания",
                status_code=503,
            ) from None
